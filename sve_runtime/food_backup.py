"""Atomic, verified food replicas. This is not a writable SLE/PG failover."""
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
from pathlib import Path
from contextlib import closing
from .config import ConfigError
from .food import hash_id
from .trace import encoded, stamp


def checksum(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as f:
        for part in iter(lambda: f.read(1024**2), b''):
            sha.update(part)
    return sha.hexdigest()


def sqlite_copy(source, destination):
    if source.is_symlink() or not source.is_file():
        raise ConfigError('Missing or unsafe source database')
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=30)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ConfigError('Database snapshot integrity failure')
            dst.execute('PRAGMA journal_mode=DELETE')
    destination.chmod(0o600)


def snapshot(food, state, destination):
    with food.operation('backup'):
        return _snapshot(food, state, destination)


def _snapshot(food, state, destination):
    if food.cfg['digestion']['role'] != 'primary' or food.readonly:
        raise ConfigError('Snapshot must originate on the primary')
    state, base = Path(state).absolute(), Path(destination).absolute()
    if base == state or base.is_relative_to(state):
        raise ConfigError('Backup destination must be outside the running state tree')
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    limits = food.cfg['digestion']['backup']
    if shutil.disk_usage(base).free < limits['min_free_bytes']:
        raise ConfigError('Insufficient backup free space')
    staging = Path(tempfile.mkdtemp(prefix='.food-snapshot-', dir=base))
    try:
        (staging / 'materials/objects').mkdir(parents=True, mode=0o700)
        (staging / 'traces').mkdir(mode=0o700)
        # Writers publish immutable blobs BEFORE metadata, food BEFORE traces.
        # Capture the dependent DB first; then capture its dependencies and CAS.
        # No garbage collector deletes immutable objects in v1.2.
        with food.lock:
            sqlite_copy(state / 'traces/tfw.sqlite3', staging / 'traces/tfw.sqlite3')
            sqlite_copy(food.path.absolute(), staging / 'materials/food.sqlite3')
            sqlite_copy(food.materials.index.absolute(), staging / 'materials/materials.sqlite3')
            total = sum(p.stat().st_size for p in staging.rglob('*.sqlite3'))
            for source in sorted(food.materials.objects.iterdir()):
                if source.name.startswith('object-'):
                    continue  # An unpublished atomic-write temporary is not a CAS reference.
                hash_id(source.name)
                if source.is_symlink() or not source.is_file():
                    raise ConfigError('Unsafe CAS object in backup')
                total += source.stat().st_size
                if total > limits['max_bytes'] or shutil.disk_usage(base).free < limits['min_free_bytes']:
                    raise ConfigError('Food backup exceeds disk/size policy')
                target = staging / 'materials/objects' / source.name
                # Independent byte copies; no hardlinks to mutable filesystem state.
                shutil.copyfile(source, target); target.chmod(0o600)
                if checksum(target) != source.name:
                    raise ConfigError('Food object checksum mismatch during backup')
            files = {p.relative_to(staging).as_posix(): checksum(p)
                     for p in sorted(staging.rglob('*')) if p.is_file()}
            manifest = {'schema': 'sve.food.backup.v1', 'release': '1.2.0', 'created': stamp(),
                        'authority': 'read-only-food-replica', 'operational_credentials_included': False,
                        'files': files, 'size_bytes': total,
                        'scope': 'Materials, digestion index and trace mirror; not PostgreSQL or complete application recovery'}
            raw = encoded(manifest).encode()
            (staging / 'FOOD_BACKUP.json').write_bytes(raw)
            (staging / 'FOOD_BACKUP.sha256').write_text(hashlib.sha256(raw).hexdigest() + '\n')
            for path in staging.rglob('*'):
                if path.is_file():
                    with path.open('rb') as f:
                        os.fsync(f.fileno())
            verify(staging)
            name = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex[:8]
            target = base / name
            os.replace(staging, target)
            fd, latest = tempfile.mkstemp(prefix='.latest-', dir=base)
            with os.fdopen(fd, 'w') as f:
                f.write(name + '\n'); f.flush(); os.fsync(f.fileno())
            os.replace(latest, base / 'LATEST')
            # Prune only completed, verified snapshots owned by this component.
            completed = sorted((p for p in base.iterdir() if p.is_dir() and (p / 'FOOD_BACKUP.json').is_file()),
                               key=lambda p: json.loads((p / 'FOOD_BACKUP.json').read_text())['created'])
            for old in completed[:-limits['retain']]:
                verify(old)
                shutil.rmtree(old)
            return {'snapshot': str(target), 'manifest_sha256': hashlib.sha256(raw).hexdigest(),
                    'bytes': total, 'authority': manifest['authority']}
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def verify(directory):
    directory = Path(directory).absolute()
    if directory.is_symlink():
        raise ConfigError('Replica directory cannot be a symlink')
    for p in directory.rglob('*'):
        if p.is_symlink() or (not p.is_dir() and not p.is_file()):
            raise ConfigError('Replica contains a link or special file')
    raw = (directory / 'FOOD_BACKUP.json').read_bytes()
    if len(raw) > 32*1024**2 or hashlib.sha256(raw).hexdigest() != (directory / 'FOOD_BACKUP.sha256').read_text().strip():
        raise ConfigError('Backup manifest checksum mismatch')
    manifest = json.loads(raw)
    if manifest.get('schema') != 'sve.food.backup.v1' or manifest.get('authority') != 'read-only-food-replica' or manifest.get('operational_credentials_included') is not False:
        raise ConfigError('Unsupported food replica manifest')
    required = {'materials/materials.sqlite3', 'materials/food.sqlite3', 'traces/tfw.sqlite3'}
    if not isinstance(manifest.get('files'), dict) or not required <= set(manifest['files']):
        raise ConfigError('Food backup database set incomplete')
    allowed = required | {'materials/objects/' + hash_id(p.name) for p in (directory / 'materials/objects').iterdir()}
    if set(manifest['files']) != allowed:
        raise ConfigError('Unexpected or missing replica file')
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()}
    if actual != allowed | {'FOOD_BACKUP.json', 'FOOD_BACKUP.sha256'}:
        raise ConfigError('Replica has unlisted files')
    for name, sha in manifest['files'].items():
        if checksum(directory / name) != hash_id(sha):
            raise ConfigError('Backup file checksum mismatch')
        if name.startswith('materials/objects/') and sha != name.rsplit('/', 1)[1]:
            raise ConfigError('Backup CAS address mismatch')
    for name in required:
        with sqlite3.connect((directory / name).as_uri() + '?mode=ro&immutable=1', uri=True) as c:
            if c.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ConfigError('Backup database integrity failure')
    # Verify every material/food reference; a readable DB alone is insufficient.
    with sqlite3.connect((directory / 'materials/materials.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True) as c:
        items = c.execute('SELECT id,body FROM materials').fetchall()
    def blob(sha):
        p = directory / 'materials/objects' / hash_id(sha)
        if not p.is_file() or checksum(p) != sha:
            raise ConfigError('Replica reference has no valid blob')
    for sha, body in items:
        blob(sha)
        if hashlib.sha256(body.encode()).hexdigest() != sha:
            raise ConfigError('Replica material envelope mismatch')
        item = json.loads(body)
        if item['kind'] == 'hybrid':
            for ref in item['refs']:
                blob(ref)
        else:
            for key in ('original_sha256', 'text_sha256', 'segments_sha256'):
                if item.get(key):
                    blob(item[key])
            for child in item['children']:
                blob(child['sha256'])
    with sqlite3.connect((directory / 'materials/food.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True) as c:
        for table in ('digestions', 'chunks', 'snapshots'):
            for sha, body in c.execute(f'SELECT id,body FROM {table}'):
                blob(sha)
                if hashlib.sha256(body.encode()).hexdigest() != sha:
                    raise ConfigError('Replica food envelope mismatch')
                item = json.loads(body)
                for ref in item.get('chunks', []) + item.get('digestions', []):
                    blob(ref)
    return manifest


def restore(directory, destination):
    manifest = verify(directory)
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ConfigError('Restore requires a new empty destination; stop/fence the old service separately')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.food-restore-', dir=destination.parent))
    try:
        shutil.copytree(directory, staging, dirs_exist_ok=True)
        verify(staging)
        os.replace(staging, destination)
        return {'restored': str(destination), 'created': manifest['created'], 'authority': manifest['authority']}
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def replica_age(state, max_age):
    path = Path(state) / 'FOOD_BACKUP.json'
    if not path.is_file():
        raise ConfigError('Replica requires a verified restored food snapshot')
    manifest = json.loads(path.read_text())
    created = dt.datetime.fromisoformat(manifest['created'])
    age = (dt.datetime.now(dt.timezone.utc) - created).total_seconds()
    if age < -60 or age > max_age:
        raise ConfigError('Food replica is stale or its clock is invalid; synchronize a new snapshot')
    return max(0, int(age))
