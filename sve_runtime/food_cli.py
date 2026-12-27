"""Food ingestion/server/snapshot operations; standalone or ./colony.sh food."""
import argparse
import json
import os
import sys
import threading
from pathlib import Path
from .config import ConfigError, load, load_env
from .food import Food
from .materials import Materials
from .food_sources import sync
from .food_backup import snapshot, verify, restore

ROOT = Path(__file__).resolve().parent.parent


def main(args=None):
    p = argparse.ArgumentParser()
    p.add_argument('--config', default=os.getenv('SVE_CONFIG', str(ROOT / 'config/colony.yaml')))
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('sync', 'status', 'watch', 'backup', 'backup-watch'):
        sub.add_parser(name)
    listing = sub.add_parser('list')
    listing.add_argument('--offset', type=int, default=0)
    listing.add_argument('--limit', type=int, default=20)
    digest_parser = sub.add_parser('digest'); digest_parser.add_argument('material_sha256')
    for name in ('verify-backup', 'restore'):
        parser = sub.add_parser(name); parser.add_argument('snapshot')
        if name == 'restore':
            parser.add_argument('destination')
    server = sub.add_parser('mcp')
    server.add_argument('--transport', choices=['stdio', 'http'], default='http')
    server.add_argument('--external', action='store_true', help='Limit local stdio to externally shareable food')
    a = p.parse_args(args)
    if not os.getenv('SVE_IN_CONTAINER'):
        load_env(ROOT / '.env')
    cfg = load(a.config)
    state = Path(os.getenv('SVE_STATE_DIR') or ROOT / cfg['deployment']['state_dir']).absolute()
    backup_dir = Path('/backups/food') if os.getenv('SVE_IN_CONTAINER') else Path(ROOT / cfg['digestion']['backup']['directory']).absolute()
    if a.command in {'verify-backup', 'restore'}:
        value = verify(a.snapshot) if a.command == 'verify-backup' else restore(a.snapshot, a.destination)
    elif a.command == 'mcp':
        from .food_mcp import FoodAccess, build, http_app, _access
        access = FoodAccess(cfg, state, os.getenv('FOOD_USAGE_DIR') or ROOT / 'data/food-usage')
        if a.transport == 'stdio':
            _access.set('external' if a.external else 'private')
            build(access).run('stdio')
        else:
            import uvicorn
            m = cfg['digestion']['mcp']
            private, external = (os.getenv(m[k], '') for k in ('private_token_env', 'external_token_env'))
            if len(private) < 20 or len(external) < 20 or private == external:
                raise ConfigError('Distinct private/external MCP credentials of at least 20 characters required')
            host = '0.0.0.0' if os.getenv('SVE_IN_CONTAINER') else m['host']
            uvicorn.run(http_app(access), host=host, port=m['port'], log_level='warning', access_log=False,
                        limit_concurrency=m['max_inflight']*2, timeout_keep_alive=10)
        return
    else:
        if not cfg['digestion']['enabled']:
            raise ConfigError('Digestion runtime disabled')
        readonly = cfg['digestion']['role'] == 'replica'
        food = Food(Materials(state / 'materials', cfg, readonly=readonly), cfg, readonly=readonly)
        if a.command in {'watch', 'backup-watch'}:
            if readonly:
                raise ConfigError('No sync/backup writer on a food replica')
            import signal
            stop = threading.Event()
            for s in (signal.SIGTERM, signal.SIGINT):
                signal.signal(s, lambda *_: stop.set())
            interval = cfg['digestion']['sync' if a.command == 'watch' else 'backup']['interval_seconds']
            while not stop.is_set():
                try:
                    value = sync(food, ROOT) if a.command == 'watch' else snapshot(food, state, backup_dir)
                    print(json.dumps({'event': 'food_sync' if a.command == 'watch' else 'food_backup', 'result': value}), flush=True)
                except Exception as e:
                    print(json.dumps({'event': 'food_maintenance_failed', 'error_type': type(e).__name__,
                                      'message': str(e) if isinstance(e, ConfigError) else None}), flush=True)
                stop.wait(interval)
            return
        value = {'sync': lambda: sync(food, ROOT), 'status': food.stats,
                 'list': lambda: food.sources(a.offset, a.limit),
                 'digest': lambda: food.digest(a.material_sha256),
                 'backup': lambda: snapshot(food, state, backup_dir)}[a.command]()
    print(json.dumps(value, ensure_ascii=False, indent=2))
    if isinstance(value, dict) and value.get('ok') is False:
        raise SystemExit(1)


if __name__ == '__main__':
    try:
        main()
    except (ConfigError, OSError, ValueError) as e:
        print(json.dumps({'error_type': type(e).__name__, 'message': str(e)}), file=sys.stderr)
        raise SystemExit(1)
