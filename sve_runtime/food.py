"""Immutable digestion, bounded bites and CPU lexical search.

SVE License v6.0. Original materials never acquire instruction authority.
"""
import base64
import hashlib
import importlib.metadata
import json
import re
import sqlite3
import threading
import os
from contextlib import contextmanager
from .config import ConfigError
from .food_config import initial_context_budget
from .sandbox import isolated
from .trace import digest, encoded
HEADING = re.compile(r"^#{1,6}\s")


def hash_id(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ConfigError('Expected immutable food SHA-256')
    return value


class Food:
    def __init__(self, materials, cfg, *, readonly=False):
        self.materials, self.cfg, self.readonly = materials, cfg, readonly
        self.path = materials.root / 'food.sqlite3'
        self.lock = threading.RLock()
        self.policy = {
            'schema': 'sve.digestion.policy.v1',
            'parser': 'sve-parser-1.2.0',
            'pypdf': importlib.metadata.version('pypdf'),
            'materials': cfg['materials'],
            'chunks': cfg['digestion']['chunks']}
        if readonly:
            if not self.path.is_file() or self.path.is_symlink():
                raise ConfigError('Food index missing; digest on the primary first')
            return
        with self.db(write=True) as c:
            c.executescript("""
                -- MCP uses a physically read-only state mount. Cold WAL reads
                -- would require creating -wal/-shm files on that mount.
                PRAGMA journal_mode=DELETE;
                CREATE TABLE IF NOT EXISTS digestions(
                    id TEXT PRIMARY KEY, material TEXT NOT NULL, policy TEXT NOT NULL, body TEXT NOT NULL,
                    UNIQUE(material,policy));
                CREATE TABLE IF NOT EXISTS chunks(
                    id TEXT PRIMARY KEY, digestion TEXT NOT NULL, ordinal INTEGER NOT NULL,
                    body TEXT NOT NULL, UNIQUE(digestion,ordinal));
                CREATE VIRTUAL TABLE IF NOT EXISTS chunk_search USING fts5(id UNINDEXED,digestion UNINDEXED,text);
                CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_versions(
                    source TEXT NOT NULL, key TEXT NOT NULL, original TEXT NOT NULL,
                    data_class TEXT NOT NULL, material TEXT NOT NULL, created TEXT NOT NULL,
                    UNIQUE(source,key,original,data_class));
                CREATE TABLE IF NOT EXISTS source_heads(
                    source TEXT NOT NULL, key TEXT NOT NULL, material TEXT NOT NULL,
                    seen_run TEXT NOT NULL, available INTEGER NOT NULL, PRIMARY KEY(source,key));
                CREATE TABLE IF NOT EXISTS sync_runs(id TEXT PRIMARY KEY,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_scans(
                    source TEXT PRIMARY KEY,run TEXT NOT NULL,policy TEXT NOT NULL,
                    entries TEXT NOT NULL,cursor INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS source_scheduler(id INTEGER PRIMARY KEY,next_source INTEGER NOT NULL);
                INSERT OR IGNORE INTO source_scheduler VALUES(1,0);
            """)
            for table in ('digestions', 'chunks', 'snapshots', 'source_versions', 'sync_runs'):
                for op in ('UPDATE', 'DELETE'):
                    c.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'food history is immutable'); END")
        self.path.chmod(0o600)

    @contextmanager
    def db(self, *, write=False):
        if write and self.readonly:
            raise ConfigError('Food replica is read-only')
        c = sqlite3.connect(self.path if write else self.path.absolute().as_uri() + '?mode=ro',
                            timeout=30, uri=not write)
        try:
            if write:
                c.execute('PRAGMA synchronous=EXTRA')
            yield c
            if write:
                c.commit()
        finally:
            c.close()

    @contextmanager
    def operation(self, name):
        if self.readonly or name not in {'sync', 'backup'}:
            raise ConfigError('Invalid food writer operation')
        import fcntl
        fd = os.open(self.materials.root / ('.food-' + name + '.lock'),
                     os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ConfigError('Another food ' + name + ' process is already running') from None
            yield
        finally:
            os.close(fd)

    def _manifest(self, table, sha):
        if table not in {'digestions', 'snapshots', 'chunks'}:
            raise ConfigError('Unknown food collection')
        with self.db() as c:
            row = c.execute(f'SELECT body FROM {table} WHERE id=?', (hash_id(sha),)).fetchone()
        if not row or hashlib.sha256(row[0].encode()).hexdigest() != sha:
            raise ConfigError('Food reference missing or checksum mismatch')
        if self.materials.read(sha) != row[0].encode():
            raise ConfigError('Food CAS differs from its immutable index')
        return json.loads(row[0])

    def digestion(self, sha):
        item = self._manifest('digestions', sha)
        self.materials.get(item['material_sha256'])
        return item

    def snapshot(self, sha):
        return self._manifest('snapshots', sha)

    def digest(self, material_sha):
        if self.readonly:
            raise ConfigError('Digest only on the primary')
        with self.lock:
            item = self.materials.get(material_sha)
            if item['kind'] == 'hybrid':
                return {'snapshot_sha256': self.freeze([material_sha])}
            policy_sha = digest(self.policy)
            with self.db() as c:
                row = c.execute('SELECT id FROM digestions WHERE material=? AND policy=?',
                                (material_sha, policy_sha)).fetchone()
            if row:
                return {'sha256': row[0], **self.digestion(row[0])}
            if item.get('segments_sha256'):
                segments = json.loads(self.materials.read(item['segments_sha256']))
            else:
                parsed = isolated('parse', {'kind': item['kind'], 'raw': base64.b64encode(
                    self.materials.read(item['original_sha256'])).decode()}, self.cfg['materials'])
                segments = parsed['segments']
            bite_policy = self.cfg['digestion']['chunks']
            chunks, total, truncated = [], 0, False
            for segment in segments:
                text, position, newlines, heading, carry = segment['text'], 0, 0, None, ''
                while position < len(text):
                    if len(chunks) >= bite_policy['max_per_material']:
                        truncated = True
                        break
                    rest = text[position:position + bite_policy['max_bytes']]
                    part = rest.encode()[:bite_policy['max_bytes']].decode('utf-8', errors='ignore')
                    if not part:
                        raise ConfigError('Chunk cannot hold one Unicode codepoint')
                    # Offsets are Unicode characters in extracted text, not PDF byte offsets.
                    last_heading = carry.strip() if HEADING.match(carry) else heading
                    locator = {**segment['locator'], 'char_start': position,
                               'char_end': position + len(part),
                               'line_start': newlines + 1,
                               'line_end': newlines + part.count('\n') + 1}
                    if last_heading:
                        locator['heading'] = last_heading[:256]
                    chunk = {'schema': 'sve.food.chunk.v1', 'material_sha256': material_sha,
                             'original_sha256': item['original_sha256'], 'policy_sha256': policy_sha,
                             'ordinal': len(chunks), 'locator': locator, 'text': part,
                             'instruction_authority': False}
                    chunks.append((digest(chunk), chunk))
                    pieces = (carry + part).splitlines(keepends=True)
                    carry = pieces.pop()[:4096] if pieces[-1].splitlines()[0] == pieces[-1] else ''
                    heading = next((x.strip() for x in map(lambda q: q.splitlines()[0], reversed(pieces)) if HEADING.match(x)), heading)
                    newlines += part.count('\n'); position += len(part); total += len(part.encode())
                if truncated:
                    break
            notes = list(item['notes'])
            quarantined = isinstance(item.get('source'), dict) and item['source'].get('quarantined') is True
            if quarantined:
                notes.append('Parser failed; original quarantined as opaque bytes and requires human inspection')
            if truncated:
                notes.append('Chunk count limit reached; original retained')
            manifest = {'schema': 'sve.digestion.v1', 'material_sha256': material_sha,
                        'original_sha256': item['original_sha256'], 'name': item['name'],
                        'kind': item['kind'], 'data_class': item['data_class'],
                        'status': 'quarantined' if quarantined else ('opaque' if not chunks else 'digested'),
                        'policy_sha256': policy_sha, 'policy': self.policy,
                        'chunks': [sha for sha, _ in chunks], 'text_bytes': total,
                        'notes': notes, 'instruction_authority': False}
            sha = digest(manifest)
            self.materials.put(encoded(manifest).encode())
            for cid, chunk in chunks:
                self.materials.put(encoded(chunk).encode())
            with self.db(write=True) as c:
                c.execute('BEGIN IMMEDIATE')
                c.execute('INSERT OR IGNORE INTO digestions VALUES(?,?,?,?)',
                          (sha, material_sha, policy_sha, encoded(manifest)))
                for cid, chunk in chunks:
                    inserted = c.execute('INSERT OR IGNORE INTO chunks VALUES(?,?,?,?)',
                                         (cid, sha, chunk['ordinal'], encoded(chunk))).rowcount
                    if inserted:
                        c.execute('INSERT INTO chunk_search VALUES(?,?,?)', (cid, sha, chunk['text']))
            return {'sha256': sha, **manifest}

    def freeze(self, refs):
        if not isinstance(refs, list) or not refs or len(refs) > 64:
            raise ConfigError('Freeze requires 1..64 material references')
        expanded, digestions, classes = set(), [], []
        def add(sha, depth=0):
            if depth > 8 or len(expanded) >= 128:
                raise ConfigError('Food hybrid expansion limit exceeded')
            if sha in expanded:
                return
            expanded.add(sha)
            item = self.materials.get(sha)
            classes.append(item['data_class'])
            if item['kind'] == 'hybrid':
                for child in item['refs']:
                    add(child, depth + 1)
            else:
                digestions.append(self.digest(sha)['sha256'])
        for ref in refs:
            add(ref)
        snap = {'schema': 'sve.food.snapshot.v1', 'refs': refs, 'digestions': digestions,
                'data_class': 'private' if 'private' in classes else 'external',
                'instruction_authority': False}
        sha = self.materials.put(encoded(snap).encode())
        with self.db(write=True) as c:
            c.execute('INSERT OR IGNORE INTO snapshots VALUES(?,?)', (sha, encoded(snap)))
        return sha

    def prepare_packet(self, packet):
        p = packet['payload']
        refs = p.get('food_refs', [])
        if not refs:
            if p.get('food_snapshot'):
                raise ConfigError('Food snapshot requires its original food_refs')
            return
        wanted = self.freeze(refs)
        if p.get('food_snapshot') and p['food_snapshot'] != wanted:
            raise ConfigError('Supplied food snapshot differs from the selected materials/policy')
        if p.get('data_class', self.cfg['autonomy']['default_data_class']) == 'external' and self.snapshot(wanted)['data_class'] == 'private':
            raise ConfigError('Private food cannot enter an external task')
        p['food_snapshot'] = wanted

    def grant(self, sha, data_class='private'):
        snap = self.snapshot(sha)
        if data_class not in {'private', 'external'} or (data_class == 'external' and snap['data_class'] == 'private'):
            raise ConfigError('Food privacy boundary denied access')
        return FoodGrant(self, sha, snap)

    def stats(self):
        with self.db() as c:
            return {t: c.execute(f'SELECT count(*) FROM {t}').fetchone()[0]
                    for t in ('digestions', 'chunks', 'snapshots', 'source_versions', 'sync_runs')}

    def sources(self, offset=0, limit=20):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ConfigError('Invalid source catalog page')
        with self.db() as c:
            rows = c.execute('SELECT source,key,material,available FROM source_heads ORDER BY source,key LIMIT ? OFFSET ?',
                             (limit + 1, offset)).fetchall()
        return {'items': [{'source': s, 'key': k, 'material_sha256': sha, 'available': bool(available),
                           'data_class': self.materials.get(sha)['data_class']} for s, k, sha, available in rows[:limit]],
                'next_offset': offset + limit if len(rows) > limit else None}


class FoodGrant:
    """Read capabilities are always limited to one frozen task snapshot."""
    def __init__(self, depot, sha, snapshot):
        self.depot, self.sha, self.snapshot = depot, sha, snapshot

    def catalog(self, offset=0, limit=10):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 20:
            raise ConfigError('Invalid catalog page')
        entries = self.snapshot['digestions'][offset:offset + limit]
        items = []
        for sha in entries:
            d = self.depot.digestion(sha)
            items.append({'digestion_sha256': sha, 'material_sha256': d['material_sha256'],
                          'name': d['name'], 'kind': d['kind'], 'chunks': len(d['chunks']),
                          'status': d['status'],
                          'notes': d['notes'], 'original_sha256': d['original_sha256']})
        return {'snapshot_sha256': self.sha, 'items': items,
                'next_offset': offset + limit if offset + limit < len(self.snapshot['digestions']) else None}

    def read(self, digestion_sha256, offset=0, limit=1):
        if digestion_sha256 not in self.snapshot['digestions']:
            raise ConfigError('Digestion is outside the approved food snapshot')
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 2:
            raise ConfigError('Read at most two bounded chunks at a time')
        d = self.depot.digestion(digestion_sha256)
        result = []
        for sha in d['chunks'][offset:offset + limit]:
            c = self.depot._manifest('chunks', sha)
            result.append({'sha256': sha, **c,
                           'citation': {'material_sha256': d['material_sha256'], 'locator': c['locator']}})
        return {'digestion_sha256': digestion_sha256, 'chunks': result,
                'next_offset': offset + limit if offset + limit < len(d['chunks']) else None}

    def search(self, query, limit=5):
        if not isinstance(query, str) or not 1 <= len(query) <= 512 or type(limit) is not int or not 1 <= limit <= 10:
            raise ConfigError('Invalid food search query/limit')
        tokens = re.findall(r'\w+', query, re.UNICODE)[:12]
        if not tokens:
            return {'hits': []}
        # Quote tokens ourselves: no caller-controlled FTS operators/SQL syntax.
        phrase = ' OR '.join('"' + t + '"' for t in tokens)
        allowed = self.snapshot['digestions']
        if not allowed:
            return {'hits': []}
        marks = ','.join('?' for _ in allowed)
        with self.depot.db() as c:
            rows = c.execute(f'SELECT id,digestion FROM chunk_search WHERE chunk_search MATCH ? AND digestion IN ({marks}) ORDER BY rank,id LIMIT ?',
                             (phrase, *allowed, limit)).fetchall()
        hits = []
        for cid, did in rows:
            chunk = self.depot._manifest('chunks', cid)
            if cid not in self.depot.digestion(did)['chunks']:
                raise ConfigError('Search index differs from immutable digestion')
            hits.append({'sha256': cid, 'digestion_sha256': did, 'ordinal': chunk['ordinal'],
                         'material_sha256': chunk['material_sha256'], 'locator': chunk['locator'],
                         'excerpt': chunk['text'][:240], 'instruction_authority': False})
        return {'snapshot_sha256': self.sha, 'hits': hits}

    def original(self, material_sha256):
        for sha in self.snapshot['digestions']:
            d = self.depot.digestion(sha)
            if d['material_sha256'] == material_sha256:
                return self.depot.materials.get(material_sha256)
        raise ConfigError('Original is outside the approved food snapshot')

    def initial(self, *, reserve_tool_reads=True):
        """Bounded initial bites, reserving half the context for later reads."""
        policy = self.depot.cfg['digestion']['agent']
        budget = initial_context_budget(policy) if reserve_tool_reads else policy['max_context_bytes']
        used, result = 0, []
        digestions = [(sha, self.depot.digestion(sha)) for sha in self.snapshot['digestions']]
        for offset in range(policy['initial_chunks']):
            for sha, d in digestions:
                if offset >= len(d['chunks']):
                    continue
                chunk = self.read(sha, offset)['chunks'][0]
                item = {'digestion_sha256': sha, **chunk}
                size = len(encoded(item).encode()) + (1 if result else 2)
                if used + size > budget:
                    continue
                result.append(item)
                used += size
        return result
