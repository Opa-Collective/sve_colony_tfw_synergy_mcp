#!/usr/bin/env python3
"""Verified pull over pinned SSH; restart only the read-only food service.

Run on the replica after configuring its scoped service credentials. No remote
administration is performed by building this release.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import yaml
from sve_runtime.config import ConfigError, UniqueLoader, load
from sve_runtime.food_backup import verify, restore, replica_age
from sve_runtime.http import request, RemoteError


def pull(config):
    """Fence manual/timer refreshes before downloading or changing the live path."""
    import fcntl
    setting = yaml.load(Path(config).read_text(), Loader=UniqueLoader)
    if not isinstance(setting, dict) or not isinstance(setting.get('replica_release_dir'), str):
        raise ConfigError('Replication settings missing/unknown')
    root = Path(setting['replica_release_dir']).resolve()
    cfg = load(root / setting.get('replica_config', 'config/colony.yaml'))
    if cfg['digestion']['role'] != 'replica' or cfg['deployment']['profiles'] != ['food-mcp']:
        raise ConfigError('Refusing to operate on a primary/writable integration deployment')
    fd = os.open(root / '.food-replica-pull.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ConfigError('Another food replica refresh is already running') from None
        return _pull(config)
    finally:
        os.close(fd)


def _pull(config):
    setting = yaml.load(Path(config).read_text(), Loader=UniqueLoader)
    required = {'ssh_target', 'ssh_port', 'identity_file', 'known_hosts_file', 'primary_snapshot_dir',
                'replica_release_dir', 'replica_config', 'download_dir'}
    if not isinstance(setting, dict) or set(setting) != required:
        raise ConfigError('Replication settings missing/unknown')
    target = setting['ssh_target']
    if not re.fullmatch('[a-z_][a-z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.:-]*', target):
        raise ConfigError('Invalid pinned SSH target')
    remote = setting['primary_snapshot_dir']
    if not isinstance(remote, str) or not re.fullmatch('/[a-zA-Z0-9_./-]+', remote) or '..' in Path(remote).parts:
        raise ConfigError('Unsafe remote snapshot root')
    if type(setting['ssh_port']) is not int or not 1 <= setting['ssh_port'] <= 65535:
        raise ConfigError('Invalid SSH port')
    root = Path(setting['replica_release_dir']).resolve()
    cfg = load(root / setting['replica_config'])
    if cfg['digestion']['role'] != 'replica' or cfg['deployment']['profiles'] != ['food-mcp']:
        raise ConfigError('Refusing to operate on a primary/writable integration deployment')
    declared_state = root / cfg['deployment']['state_dir']
    state = declared_state.resolve()
    if declared_state.is_symlink() or state == root or not state.is_relative_to(root):
        raise ConfigError('Replica state must be a real directory inside its release root')
    ssh = ['ssh', '-p', str(setting['ssh_port']), '-i', setting['identity_file'],
           '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
           '-o', 'UserKnownHostsFile=' + setting['known_hosts_file'],
           '-o', 'ConnectTimeout=10']
    latest = subprocess.run(ssh + [target, 'cat -- ' + shlex.quote(remote.rstrip('/') + '/LATEST')],
                            capture_output=True, timeout=30, check=True).stdout.decode().strip()
    if not re.fullmatch('[0-9]{8}T[0-9]{6,12}Z-[0-9a-f]{8}', latest):
        raise ConfigError('Primary LATEST pointer is not a completed food snapshot name')
    declared_base = Path(setting['download_dir']).absolute()
    base = declared_base.resolve()
    if declared_base.is_symlink() or base == state or base.is_relative_to(state):
        raise ConfigError('Replica incoming directory must be outside live state')
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    limits = cfg['digestion']['backup']
    if shutil.disk_usage(base).free < 2*limits['max_bytes'] + limits['min_free_bytes']:
        raise ConfigError('Free disk cannot hold an incoming snapshot and staged restore')
    incoming = Path(tempfile.mkdtemp(prefix='.food-incoming-', dir=base))
    staged = state.with_name(state.name + '.new-' + uuid.uuid4().hex[:8])
    old = state.with_name(state.name + '.old-' + uuid.uuid4().hex[:8])
    swapped = False
    service_stopped = False
    compose = ['docker', 'compose', '--project-directory', str(root), '--profile', 'food-mcp']
    try:
        subprocess.run(['rsync', '-a', '--no-links', '--safe-links', '--protect-args',
                        '--max-size=' + str(limits['max_bytes']), '-e', shlex.join(ssh),
                        target + ':' + remote.rstrip('/') + '/' + latest + '/', str(incoming) + '/'],
                       check=True, timeout=3600, stdout=subprocess.DEVNULL)
        manifest = verify(incoming)
        total = sum(p.stat().st_size for p in incoming.rglob('*') if p.is_file())
        if total > limits['max_bytes'] + 32*1024**2:
            raise ConfigError('Downloaded food snapshot exceeds replica capacity policy')
        replica_age(incoming, limits['max_age_seconds'])
        if state.exists() and (state / 'FOOD_BACKUP.sha256').read_bytes() == (incoming / 'FOOD_BACKUP.sha256').read_bytes():
            return {'ok': True, 'unchanged': True, 'snapshot': latest}
        restore(incoming, staged)
        subprocess.run(compose + ['stop', '--timeout', '30', 'food-mcp'], cwd=root, check=True, stdout=subprocess.DEVNULL)
        service_stopped = True
        if state.exists():
            state.rename(old)
        try:
            staged.rename(state); swapped = True
        except Exception:
            if old.exists():
                old.rename(state)
            raise
        subprocess.run(compose + ['up', '-d', '--no-deps', 'food-mcp'], cwd=root, check=True, stdout=subprocess.DEVNULL)
        ready = False
        for _ in range(10):
            try:
                health = request(f"http://127.0.0.1:{cfg['digestion']['mcp']['port']}/healthz", timeout=2)
                ready = health.get('ok') is True and health.get('role') == 'replica'
                if ready:
                    break
            except RemoteError:
                pass
            time.sleep(1)
        if not ready:
            raise ConfigError('Restored food service did not become healthy; preserving the previous replica')
        if old.exists():
            shutil.rmtree(old)
        return {'ok': True, 'snapshot': latest, 'created': manifest['created'],
                'manifest_sha256': hashlib.sha256((state / 'FOOD_BACKUP.json').read_bytes()).hexdigest()}
    except Exception:
        if swapped and old.exists():
            subprocess.run(compose + ['stop', '--timeout', '30', 'food-mcp'], cwd=root, check=False, stdout=subprocess.DEVNULL)
            failed = state.with_name(state.name + '.failed-' + uuid.uuid4().hex[:8])
            state.rename(failed); old.rename(state)
            subprocess.run(compose + ['up', '-d', '--no-deps', 'food-mcp'], cwd=root, check=False, stdout=subprocess.DEVNULL)
            shutil.rmtree(failed)
        elif service_stopped and not swapped and state.exists():
            # A failed directory rename must not strand the old replica stopped.
            subprocess.run(compose + ['up', '-d', '--no-deps', 'food-mcp'], cwd=root, check=False, stdout=subprocess.DEVNULL)
        raise
    finally:
        shutil.rmtree(incoming)
        if staged.exists():
            shutil.rmtree(staged)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default=str(ROOT / 'deploy/food_replication.yaml'))
    a = parser.parse_args()
    try:
        print(json.dumps(pull(a.config)))
    except Exception as e:
        print(json.dumps({'ok': False, 'error_type': type(e).__name__,
                          'message': str(e) if isinstance(e, ConfigError) else 'Replica pull failed; inspect SSH, disk and service state'}))
        raise SystemExit(1)
