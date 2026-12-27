"""Read-only local/S3 ingestion. Credentials never enter food or MCP replies."""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import uuid
from pathlib import Path
from .config import ConfigError
from .materials import safe_path
from .trace import encoded, stamp, digest


def selected(key, source):
    def match(pattern):
        return fnmatch.fnmatchcase(key, pattern) or (pattern.startswith('**/') and fnmatch.fnmatchcase(key, pattern[3:]))
    return (not source['include'] or any(match(p) for p in source['include'])) and not any(match(p) for p in source['exclude'])


def source_key(key):
    """Source names need not be portable output names; traversal still is forbidden."""
    if not isinstance(key, str) or not 0 < len(key) <= 4096 or key.startswith('/') or '\x00' in key or any(p in {'', '.', '..'} for p in key.split('/')):
        raise ConfigError('Invalid relative source key')
    try:
        key.encode('utf-8')
    except UnicodeEncodeError:
        raise ConfigError('Source keys must be valid UTF-8 text') from None
    return key


def material_name(source_id, key):
    name = source_id + '/' + key
    try:
        return safe_path(name)
    except ConfigError:
        # Preserve the exact source key in provenance, with a portable display
        # name for downloads. This supports dates/colons and long source paths.
        base = re.sub(r'[\\:\x00-\x1f]', '_', key.rsplit('/', 1)[-1])[:120]
        while len(base.encode('utf-8')) > 180:
            base = base[:-1]
        return safe_path(source_id + '/objects/' + hashlib.sha256(key.encode()).hexdigest()[:16] + '-' + base)


def kind_for(name, raw):
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf' or raw.startswith(b'%PDF-'):
        return 'pdf'
    if suffix == '.zip':
        return 'software'
    if raw.startswith(b'\x00asm'):
        return 'wasm'
    if b'\x00' not in raw:
        try:
            raw.decode('utf-8')
            return 'dialogue' if suffix in {'.chat', '.dialogue'} else 'text'
        except UnicodeDecodeError:
            pass
    return 'binary'


def local_keys(root, source, max_objects):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ConfigError('Local food source must be an existing directory without a root symlink')
    keys, scanned = [], 0
    for directory, folders, files in os.walk(root, followlinks=False):
        folders[:] = sorted(x for x in folders if not (Path(directory) / x).is_symlink()
                            and not any(fnmatch.fnmatchcase(str((Path(directory) / x).relative_to(root)) + '/x', p)
                                        for p in source['exclude']))
        scanned += len(files) + len(folders)
        if scanned > max_objects * 20:
            raise ConfigError('Local source scan limit exceeded; narrow its root/patterns')
        for name in sorted(files):
            key = (Path(directory) / name).relative_to(root).as_posix()
            if selected(key, source):
                source_key(key)
                keys.append(key)
                if len(keys) > max_objects:
                    raise ConfigError('Source object count exceeds complete-sync limit')
    return keys


def local_read(root, key, max_bytes):
    """Open every component with O_NOFOLLOW and directory descriptors (Linux/macOS)."""
    source_key(key)
    if not hasattr(os, 'O_NOFOLLOW'):
        raise ConfigError('Safe local ingestion requires O_NOFOLLOW')
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = key.split('/')
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory); directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as f:
            before = os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > max_bytes:
                raise ConfigError('Local food must be a bounded regular file')
            raw = f.read(max_bytes + 1)
            after = os.fstat(f.fileno())
            if len(raw) > max_bytes or len(raw) != before.st_size or (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise ConfigError('Local source changed during ingestion; retry the next sync')
            return raw
    finally:
        os.close(directory)


def s3_client(source):
    import boto3
    from botocore.config import Config
    access, secret = (os.getenv(source[k], '') for k in ('access_key_env', 'secret_key_env'))
    if not access or not secret:
        raise ConfigError('Configured S3 credentials are missing')
    # Explicit credentials avoid accidental instance metadata / ambient AWS profiles.
    return boto3.client('s3', endpoint_url=source['endpoint'], region_name=source['region'],
                        aws_access_key_id=access, aws_secret_access_key=secret,
                        config=Config(signature_version='s3v4', connect_timeout=5, read_timeout=30,
                                      retries={'mode': 'standard', 'total_max_attempts': 3},
                                      s3={'addressing_style': 'path'}, proxies={}))


def s3_keys(client, source, max_objects):
    objects, continuation, seen = [], None, set()
    while True:
        args = {'Bucket': source['bucket'], 'Prefix': source['prefix'], 'MaxKeys': 1000}
        if continuation:
            args['ContinuationToken'] = continuation
        page = client.list_objects_v2(**args)
        for item in page.get('Contents', []):
            key = item['Key']
            if not key.startswith(source['prefix']):
                raise ConfigError('S3 returned an object outside the configured prefix')
            if key.endswith('/') or not selected(key, source):
                continue
            source_key(key)
            objects.append({k: item[k] for k in ('Key', 'Size', 'ETag') if k in item})
            if len(objects) > max_objects:
                raise ConfigError('S3 source exceeds complete-sync object count')
        if not page.get('IsTruncated'):
            return objects
        continuation = page.get('NextContinuationToken')
        if not continuation or continuation in seen or len(seen) >= max_objects:
            raise ConfigError('S3 pagination is incomplete or repeats')
        seen.add(continuation)


def s3_read(client, source, item, max_bytes):
    if type(item.get('Size')) is not int or not 0 <= item['Size'] <= max_bytes:
        raise ConfigError('S3 object exceeds upload limit')
    args = {'Bucket': source['bucket'], 'Key': item['Key']}
    if item.get('ETag'):
        args['IfMatch'] = item['ETag']
    response = client.get_object(**args)
    body = response['Body']
    try:
        if response.get('ContentLength') != item['Size']:
            raise ConfigError('S3 object changed since enumeration')
        raw = body.read(max_bytes + 1)
        if len(raw) != item['Size']:
            raise ConfigError('S3 object length differs from complete response')
        # ETag is an opaque precondition, never treated as a content hash.
        return raw
    finally:
        body.close()


def sync(food, root):
    with food.operation('sync'):
        return _sync(food, root)


def _sync(food, root):
    if food.readonly or food.cfg['digestion']['role'] != 'primary':
        raise ConfigError('Only the primary can synchronize sources')
    limits = food.cfg['digestion']['sync']
    if shutil.disk_usage(food.materials.root).free < limits['min_free_bytes']:
        raise ConfigError('Insufficient free space for food synchronization')
    results, total_bytes, total_objects = [], 0, 0
    with food.lock:
        sources = [s for s in food.cfg['digestion']['sources'] if s['enabled']]
        with food.db(write=True) as c:
            turn = c.execute('SELECT next_source FROM source_scheduler WHERE id=1').fetchone()[0]
            c.execute('UPDATE source_scheduler SET next_source=? WHERE id=1', (turn + 1,))
        if sources:
            start = turn % len(sources); sources = sources[start:] + sources[:start]
        per_source = max(1, limits['max_objects'] // max(1, len(sources)))
        for source in sources:
            run, heads, new, errors, complete, skipped = uuid.uuid4().hex, [], 0, [], False, []
            cursor, entries = 0, []
            try:
                client = s3_client(source) if source['kind'] == 's3' else None
                local_root = Path('/sources') / source['id'] if os.getenv('SVE_IN_CONTAINER') else (Path(root) / source.get('root', '')).absolute()
                policy = digest(source)
                with food.db() as c:
                    scan = c.execute('SELECT run,policy,entries,cursor FROM source_scans WHERE source=?', (source['id'],)).fetchone()
                if scan and scan[1] == policy:
                    run, entries, cursor = scan[0], json.loads(scan[2]), scan[3]
                else:
                    entries = s3_keys(client, source, limits['max_catalog_objects']) if client else local_keys(local_root, source, limits['max_catalog_objects'])
                    with food.db(write=True) as c:
                        c.execute('INSERT INTO source_scans VALUES(?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET run=excluded.run,policy=excluded.policy,entries=excluded.entries,cursor=0',
                                  (source['id'], run, policy, encoded(entries), 0))
                while cursor < len(entries):
                    entry = entries[cursor]
                    key = entry['Key'] if client else entry
                    if total_objects >= limits['max_objects'] or len(heads) >= per_source:
                        break
                    advertised = entry.get('Size', 0) if client else (local_root / key).lstat().st_size
                    if advertised > food.cfg['materials']['max_upload_bytes']:
                        skipped.append(key); cursor += 1
                        continue
                    if advertised > limits['max_total_bytes']:
                        raise ConfigError('One source object exceeds a full sync byte budget')
                    if total_bytes + advertised > limits['max_total_bytes']:
                        break
                    raw = s3_read(client, source, entry, food.cfg['materials']['max_upload_bytes']) if client else local_read(local_root, key, food.cfg['materials']['max_upload_bytes'])
                    total_bytes += len(raw)
                    if total_bytes > limits['max_total_bytes']:
                        raise ConfigError('Combined sync byte budget exceeded; narrow sources')
                    total_objects += 1
                    if shutil.disk_usage(food.materials.root).free < limits['min_free_bytes']:
                        raise ConfigError('Free disk reserve reached during food ingestion')
                    original = hashlib.sha256(raw).hexdigest()
                    with food.db() as c:
                        old = c.execute('SELECT material FROM source_versions WHERE source=? AND key=? AND original=? AND data_class=?',
                                        (source['id'], key, original, source['data_class'])).fetchone()
                    if old:
                        material = old[0]
                        food.materials.get(material)
                    else:
                        provenance = {'source_id': source['id'], 'key': key, 'kind': source['kind']}
                        if client and entry.get('ETag'):
                            provenance['etag'] = entry['ETag']
                        kind = kind_for(key, raw)
                        name = material_name(source['id'], key)
                        if name != source['id'] + '/' + key:
                            provenance['name_normalized'] = True
                        try:
                            item = food.materials.ingest(name, kind, raw, source['data_class'], source=provenance)
                        except ConfigError:
                            # Invalid/encrypted/unsafe packages remain inspectable originals.
                            # No extracted child or executable interpretation is granted.
                            provenance.update(quarantined=True, requested_kind=kind)
                            item = food.materials.ingest(name, 'binary', raw, source['data_class'], source=provenance)
                        material = item['sha256']
                        with food.db(write=True) as c:
                            c.execute('INSERT OR IGNORE INTO source_versions VALUES(?,?,?,?,?,?)',
                                      (source['id'], key, original, source['data_class'], material, stamp()))
                        new += 1
                    food.digest(material)
                    heads.append((source['id'], key, material, run, 1))
                    cursor += 1
                    with food.db(write=True) as c:
                        c.execute('BEGIN IMMEDIATE')
                        c.execute('INSERT INTO source_heads VALUES(?,?,?,?,?) ON CONFLICT(source,key) DO UPDATE SET material=excluded.material,seen_run=excluded.seen_run,available=1', heads[-1])
                        c.execute('UPDATE source_scans SET cursor=? WHERE source=? AND run=?', (cursor, source['id'], run))
                complete = cursor == len(entries)
                with food.db(write=True) as c:
                    if complete:
                        c.execute('BEGIN IMMEDIATE')
                        c.execute('UPDATE source_heads SET available=0 WHERE source=? AND seen_run<>?', (source['id'], run))
                        c.execute('DELETE FROM source_scans WHERE source=?', (source['id'],))
            except Exception as e:
                # Do not expose response bodies, keys, endpoints or provider credentials.
                response = getattr(e, 'response', None)
                errors.append({'error_type': type(e).__name__,
                               'code': response.get('Error', {}).get('Code') if isinstance(response, dict) else None,
                               'message': str(e) if isinstance(e, ConfigError) else 'Source sync failed; source head was not published'})
                with food.db(write=True) as c:
                    c.execute('DELETE FROM source_scans WHERE source=?', (source['id'],))
            result = {'source': source['id'], 'run': run, 'created': stamp(),
                      'ok': not errors, 'complete': complete, 'remaining_objects': len(entries)-cursor,
                      'objects': len(heads), 'new_versions': new, 'skipped_oversized': skipped, 'errors': errors}
            with food.db(write=True) as c:
                c.execute('INSERT INTO sync_runs VALUES(?,?)', (uuid.uuid4().hex, encoded(result)))
            results.append(result)
    return {'ok': all(r['ok'] for r in results), 'bytes_read': total_bytes, 'sources': results}
