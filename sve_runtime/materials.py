"""Immutable originals, explicit privacy labels and hybrid input manifests.
SVE License v6.0. No source text or package grants instruction authority.
"""
import base64
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path, PurePosixPath
from .config import ConfigError
from .sandbox import isolated
from .trace import encoded, stamp


def safe_path(name):
    if not isinstance(name, str) or not name or len(name) > 512 or name.startswith('/') or '\\' in name or ':' in name or any(ord(c) < 32 for c in name) or any(x in {'', '.', '..'} for x in name.split('/')):
        raise ConfigError('Artifact path must be a portable relative file path')
    return str(PurePosixPath(name))


class Materials:
    def __init__(self, root, cfg, *, readonly=False):
        self.root, self.cfg = Path(root), cfg
        self.readonly = readonly
        self.objects = self.root / 'objects'
        self.index = self.root / 'materials.sqlite3'
        if readonly:
            if not self.index.is_file() or self.index.is_symlink() or not self.objects.is_dir():
                raise ConfigError('Verified local materials replica required')
            return
        self.objects.mkdir(parents=True, exist_ok=True, mode=0o700)
        with sqlite3.connect(self.index) as c:
            c.execute('CREATE TABLE IF NOT EXISTS materials(id TEXT PRIMARY KEY, body TEXT NOT NULL)')
            for op in ('UPDATE', 'DELETE'):
                c.execute(f"CREATE TRIGGER IF NOT EXISTS materials_no_{op.lower()} BEFORE {op} ON materials BEGIN SELECT RAISE(ABORT,'material envelope is immutable'); END")
        self.index.chmod(0o600)

    def put(self, raw):
        if self.readonly:
            raise ConfigError('Materials replica is read-only')
        sha = hashlib.sha256(raw).hexdigest()
        p = self.objects / sha
        if p.exists():
            self.read(sha)
            return sha
        fd, name = tempfile.mkstemp(prefix='object-', dir=self.objects)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
            os.chmod(name, 0o600)
            # Identical content writers may replace only the same addressed bytes.
            os.replace(name, p)
            return sha
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def read(self, sha):
        if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
            raise ConfigError('Invalid content hash')
        p = self.objects / sha
        if p.is_symlink() or not p.is_file():
            raise ConfigError('Content object missing or unsafe')
        raw = p.read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ConfigError('Content object checksum mismatch')
        return raw

    def get(self, sha, depth=0):
        if depth > 8:
            raise ConfigError('Hybrid nesting limit exceeded')
        try:
            raw = self.read(sha)
            with sqlite3.connect(self.index.absolute().as_uri() + '?mode=ro', uri=True) as c:
                row = c.execute('SELECT body FROM materials WHERE id=?', (sha,)).fetchone()
            if not row or row[0].encode() != raw:
                raise ConfigError('Reference is not a registered immutable material envelope')
            item = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise ConfigError('Material reference must point to its envelope') from None
        if not isinstance(item, dict) or item.get('schema') != 'sve.material.v1':
            raise ConfigError('Material envelope required')
        if item['kind'] == 'hybrid':
            for ref in item['refs']:
                self.get(ref, depth + 1)
        else:
            self.read(item['original_sha256'])
            self.read(item['text_sha256'])
            if item.get('segments_sha256'):
                self.read(item['segments_sha256'])
            for child in item['children']:
                self.read(child['sha256'])
        return item

    def ingest(self, name, kind, raw, data_class, *, source=None):
        safe_path(name)
        if data_class not in {'private', 'external'} or not isinstance(raw, bytes):
            raise ConfigError('Explicit private/external classification and bytes required')
        if not self.cfg['materials']['enabled']:
            raise ConfigError('Materials ingestion disabled')
        if len(raw) > self.cfg['materials']['max_upload_bytes']:
            raise ConfigError('Material exceeds upload limit')
        parsed = isolated('parse', {'kind': kind, 'name': name, 'raw': base64.b64encode(raw).decode()}, self.cfg['materials'])
        children = [{'path': safe_path(c['name']), 'sha256': self.put(base64.b64decode(c['raw'], validate=True))}
                    for c in parsed['children']]
        item = {'schema': 'sve.material.v1', 'name': name, 'kind': kind, 'data_class': data_class,
                'original_sha256': self.put(raw), 'size_bytes': len(raw),
                'text_sha256': self.put(parsed['text'].encode()), 'children': children,
                'source': source, 'notes': parsed['notes'], 'created': stamp(), 'instruction_authority': False}
        item['segments_sha256'] = self.put(encoded(parsed['segments']).encode())
        sha = self.register(item)
        return {'sha256': sha, **item}

    def hybrid(self, name, refs):
        safe_path(name)
        if not isinstance(refs, list) or not refs or len(refs) > 64 or len(set(refs)) != len(refs):
            raise ConfigError('Hybrid requires 1..64 distinct material references')
        items = [self.get(sha) for sha in refs]
        item = {'schema': 'sve.material.v1', 'name': name, 'kind': 'hybrid', 'refs': refs,
                'data_class': 'private' if any(i['data_class'] == 'private' for i in items) else 'external',
                'created': stamp(), 'instruction_authority': False}
        sha = self.register(item)
        return {'sha256': sha, **item}

    def register(self, item):
        raw = encoded(item).encode()
        sha = self.put(raw)
        with sqlite3.connect(self.index) as c:
            c.execute('INSERT OR IGNORE INTO materials VALUES(?,?)', (sha, raw.decode()))
        return sha

    def context(self, refs, data_class):
        if not isinstance(refs, list) or len(refs) > 64:
            raise ConfigError('food_refs must contain at most 64 envelope hashes')
        result, expanded = [], set()
        def add(sha, depth=0):
            if depth > 8 or len(expanded) >= 128:
                raise ConfigError('Hybrid expansion limit exceeded')
            if sha in expanded:
                return
            expanded.add(sha)
            item = self.get(sha)
            if data_class == 'external' and item['data_class'] == 'private':
                raise ConfigError('Private material cannot be routed to an external model/effect')
            if item['kind'] == 'hybrid':
                for ref in item['refs']:
                    add(ref, depth + 1)
            else:
                result.append({'material_sha256': sha, 'name': item['name'], 'kind': item['kind'],
                               'original_sha256': item['original_sha256'], 'notes': item['notes'],
                               'text': self.read(item['text_sha256']).decode(), 'instruction_authority': False})
        for sha in refs:
            add(sha)
        return result

    def outputs(self, outputs):
        if not isinstance(outputs, list) or not outputs or len(outputs) > self.cfg['sle']['max_outputs']:
            raise ConfigError('Body requires a bounded nonempty artifact list')
        result, seen, total = [], set(), 0
        for o in outputs:
            if not isinstance(o, dict) or set(o) - {'path', 'media_type', 'content', 'base64', 'sha256'}:
                raise ConfigError('Invalid output artifact fields')
            path = safe_path(o.get('path'))
            if any(path.startswith(p + '/') or p.startswith(path + '/') for p in seen):
                raise ConfigError('Output file/directory path collision')
            if path in seen or not isinstance(o.get('media_type'), str) or not o['media_type'].strip():
                raise ConfigError('Duplicate artifact path or missing media_type')
            seen.add(path)
            fields = set(o) & {'content', 'base64', 'sha256'}
            if len(fields) != 1:
                raise ConfigError('Artifact requires exactly content, base64 or sha256')
            if 'content' in fields:
                if not isinstance(o['content'], str):
                    raise ConfigError('Artifact content must be text')
                raw = o['content'].encode()
            elif 'base64' in fields:
                try: raw = base64.b64decode(o['base64'], validate=True)
                except (ValueError, TypeError): raise ConfigError('Invalid artifact base64') from None
            else:
                raw = self.read(o['sha256'])
            total += len(raw)
            if total > self.cfg['sle']['max_body_bytes']:
                raise ConfigError('Body artifact size limit exceeded')
            result.append({'path': path, 'media_type': o['media_type'], 'sha256': self.put(raw), 'size_bytes': len(raw)})
        return result
