#!/usr/bin/env python3
"""Create a reviewable v1.2 config from v1.1 without mutating the input."""
import argparse
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import yaml
from sve_runtime.config import ConfigError, UniqueLoader, load


def migrate(source, destination):
    cfg = yaml.load(Path(source).read_text(), Loader=UniqueLoader)
    if not isinstance(cfg, dict) or str(cfg.get('version')) != '1.1.0':
        raise ConfigError('Migration input must be a v1.1.0 config')
    output = Path(destination)
    if output.exists():
        raise ConfigError('Migration output must be a new file')
    cfg['version'] = '1.2.0'
    cfg['digestion'] = yaml.load((ROOT / 'config/digestion.defaults.yaml').read_text(), Loader=UniqueLoader)['digestion']
    cfg['deployment']['profiles'] = list(dict.fromkeys(cfg['deployment']['profiles'] + ['food-mcp', 'food-sync', 'food-backup']))
    output.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    try:
        load(output)
    except Exception:
        output.unlink()
        raise
    return output


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('source'); p.add_argument('destination'); a = p.parse_args()
    try:
        print('Created v1.2 config:', migrate(a.source, a.destination))
    except (ConfigError, OSError) as e:
        p.error(str(e))
