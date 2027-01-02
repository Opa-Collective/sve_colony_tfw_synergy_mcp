"""P0 live body pointer, branch candidates, signed commit and Class-II outbox.

Local TraceStore SQLite is the authority for the body and effect release. A
PostgreSQL task decision is a reconciled prerequisite, not a distributed commit.
External services must implement idempotency themselves; ambiguous delivery is
held for human reconciliation. SVE License v7.0.
"""
import base64
import hashlib
import json
import os
import re
import threading
import uuid
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from .config import ConfigError
from .http import request, RemoteError
from .sandbox import isolated
from .trace import digest, encoded, nonempty, stamp

ZERO = '0' * 64


class Cell:
    def __init__(self, store, materials, cfg):
        self.store, self.materials, self.cfg = store, materials, cfg
        self.slots = threading.BoundedSemaphore(cfg['wasm']['max_concurrency'])
        seed = os.getenv(cfg['sle']['signing_key_env'])
        if seed:
            if not re.fullmatch('[0-9a-fA-F]{64}', seed):
                raise ConfigError('Cell signing key must be a 32-byte hex Ed25519 seed')
            raw = bytes.fromhex(seed)
        else:
            # Local host mode may keep the generated seed with backed-up state.
            path = store.root / 'cell-signing.key'
            if not path.exists():
                try:
                    with path.open('xb') as f:
                        os.chmod(path, 0o600); f.write(os.urandom(32)); f.flush(); os.fsync(f.fileno())
                except FileExistsError:
                    pass
            if path.is_symlink() or (path.stat().st_mode & 0o077):
                raise ConfigError('Cell signing file must be private and not a link')
            raw = path.read_bytes()
        self.key = Ed25519PrivateKey.from_private_bytes(raw)
        self.public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        with store.db() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS cell_meta(name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS bodies(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS heads(project TEXT PRIMARY KEY, head TEXT NOT NULL, generation INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS certificates(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, project TEXT NOT NULL, candidate_id TEXT NOT NULL,
                    certificate_id TEXT NOT NULL, ordinal INTEGER NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL,
                    claim TEXT, receipt TEXT, UNIQUE(candidate_id,ordinal));
                CREATE TABLE IF NOT EXISTS effect_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    effect_id TEXT NOT NULL, previous TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, body TEXT NOT NULL);
            ''')
            for table in ('cell_meta', 'bodies', 'candidates', 'certificates', 'effect_events'):
                for op in ('UPDATE', 'DELETE'):
                    c.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'authority record is immutable'); END")
            c.execute('INSERT OR IGNORE INTO cell_meta VALUES(?,?)', ('public_key', self.public))
            if c.execute("SELECT value FROM cell_meta WHERE name='public_key'").fetchone()[0] != self.public:
                raise ConfigError('Signing key differs from the pinned cell identity; restore the original key')
            c.commit()

    def project(self, name):
        if not isinstance(name, str) or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', name):
            raise ConfigError('Project name must be a portable lower-case slug')
        return name

    def head(self, project, c=None):
        self.project(project)
        if c is None:
            with self.store.db() as con:
                return self.head(project, con)
        row = c.execute('SELECT head,generation FROM heads WHERE project=?', (project,)).fetchone()
        head, gen = (row[0], row[1]) if row else (ZERO, 0)
        body = self.body(head, c) if head != ZERO else {'state': {}, 'outputs': [], 'food_refs': []}
        return {'project': project, 'head': head, 'generation': gen, 'body': body}

    def body(self, sha, c=None):
        if c is None:
            with self.store.db() as con:
                return self.body(sha, con)
        row = c.execute('SELECT body FROM bodies WHERE id=?', (sha,)).fetchone()
        if not row:
            raise ConfigError('Body snapshot missing')
        body = json.loads(row[0])
        if digest(body) != sha:
            raise ConfigError('Body snapshot integrity failure')
        for out in body['outputs']:
            self.materials.read(out['sha256'])
        return body

    def candidate(self, sha, c=None):
        if c is None:
            with self.store.db() as con:
                return self.candidate(sha, con)
        row = c.execute('SELECT body FROM candidates WHERE id=?', (sha,)).fetchone()
        if not row or digest(json.loads(row[0])) != sha:
            raise ConfigError('Candidate missing or checksum mismatch')
        return json.loads(row[0])

    def validate_effects(self, effects, data_class):
        policy = self.cfg['effects']
        if not isinstance(effects, list) or len(effects) > policy['max_per_candidate']:
            raise ConfigError('Effect manifest exceeds policy')
        if effects and not policy['enabled']:
            raise ConfigError('External effects disabled')
        for e in effects:
            if not isinstance(e, dict) or set(e) != {'connector', 'payload'}:
                raise ConfigError('Effects require exactly connector and payload; guest URLs are forbidden')
            c = policy['connectors'].get(e['connector'])
            if not c or not c['enabled']:
                raise ConfigError('Effect connector disabled or unknown')
            if data_class == 'private' and not c['allow_private_data']:
                raise ConfigError('Connector is not authorized to receive private material/results')
            if len(encoded(e['payload']).encode()) > policy['max_payload_bytes']:
                raise ConfigError('Effect payload exceeds policy')
        return effects

    def stage(self, task, result, execution):
        trace = self.store.by_task(task['id'])
        if not trace or trace['lifecycle'] != 'ONB':
            raise ConfigError('Candidate staging requires a started approved TFW trace')
        spec = task['payload'].get('body')
        if not isinstance(spec, dict) or set(spec) != {'project', 'expected_head'}:
            raise ConfigError('payload.body requires exactly project and expected_head')
        project, expected = self.project(spec['project']), spec['expected_head']
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ConfigError('Explicit body expected_head SHA-256 required')
        if set(result) != {'state', 'outputs', 'effects'}:
            raise ConfigError('Body result requires exactly state, outputs, effects')
        if not isinstance(result['outputs'], list) or any(isinstance(o, dict) and 'sha256' in o for o in result['outputs']):
            raise ConfigError('Guest/model outputs must carry their own content; arbitrary host object references grant no authority')
        body = {'schema': 'sve.body.v1', 'branch_trace_id': trace['id'], 'parent_head': expected, 'state': result['state'],
                'outputs': self.materials.outputs(result['outputs']), 'food_refs': task['payload'].get('food_refs', [])}
        if task['payload'].get('food_snapshot'):
            body['food_snapshot'] = task['payload']['food_snapshot']
        encoded(body)
        sha = digest(body)
        self.validate_effects(result['effects'], task['payload']['data_class'])
        allowed = task['payload'].get('effect_permissions', [])
        if any(e['connector'] not in allowed for e in result['effects']):
            raise ConfigError('Effect connector was not granted by the frozen executable plan')
        candidate = {'schema': 'sve.sle.candidate.v1', 'trace_id': trace['id'], 'task_id': task['id'],
                     'plan_digest': trace['plan_digest'], 'project': project, 'expected_head': expected,
                     'body_sha256': sha, 'effects': result['effects'], 'execution': execution,
                     'data_class': task['payload']['data_class'], 'policy_digest': digest(self.cfg)}
        cid = digest(candidate)
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if self.head(project, c)['head'] != expected:
                raise ConfigError('Shadow base is stale; start a new bounded trace on the current head')
            c.execute('INSERT OR IGNORE INTO bodies VALUES(?,?)', (sha, encoded(body)))
            c.execute('INSERT OR IGNORE INTO candidates VALUES(?,?)', (cid, encoded(candidate)))
            c.commit()
        return {'candidate_id': cid, 'body_sha256': sha, 'project': project, 'expected_head': expected,
                'effect_count': len(result['effects']), 'authority': 'shadow-candidate'}

    def execute(self, task, food):
        p = task['payload']
        execution = p.get('execution')
        if not isinstance(execution, dict) or set(execution) != {'engine', 'module_sha256', 'input'} or execution['engine'] != 'wasm':
            raise ConfigError('Wasm execution requires exactly engine, module_sha256 and input')
        if not self.cfg['wasm']['enabled']:
            raise ConfigError('Wasm execution disabled')
        spec = p.get('body', {})
        h = self.head(spec.get('project'))
        if h['head'] != spec.get('expected_head'):
            raise ConfigError('Wasm shadow expected_head is stale')
        raw_input = encoded({'schema': 'sve.wasm.input.v1', 'input': execution['input'], 'live': h,
                             'food': food, 'plan': task['tfw_context']['plan']}).encode()
        raw_module = self.materials.read(execution['module_sha256'])
        record = {'engine': 'wasm', 'module_sha256': execution['module_sha256'],
                  'input_sha256': self.materials.put(raw_input), 'policy_digest': digest(self.cfg['wasm'])}
        result = self.run_module(raw_module, raw_input)
        record.update(runtime=result['runtime'], output_sha256=self.materials.put(encoded(result['output']).encode()),
                      fuel_used=result['fuel_used'])
        return {'role': task['role'], 'runtime': 'wasm', 'human_required': True, 'hard_gates': {},
                'sle': self.stage(task, result['output'], record), 'execution': record,
                'source_refs': p.get('food_refs', []), 'proposal': 'Wasm produced a bounded body candidate; effects held in escrow'}

    def run_module(self, raw_module, raw_input):
        if not self.slots.acquire(blocking=False):
            raise ConfigError('Wasm concurrency limit reached; inspect before resubmitting')
        try:
            return isolated('wasm', {'module': base64.b64encode(raw_module).decode(),
                                     'input': base64.b64encode(raw_input).decode()}, self.cfg['wasm'])
        finally:
            self.slots.release()

    def replay(self, cid):
        candidate = self.candidate(cid)
        ex = candidate['execution']
        if ex.get('engine') != 'wasm' or ex['policy_digest'] != digest(self.cfg['wasm']):
            raise ConfigError('Replay requires the frozen Wasm policy; model calls are not replayed')
        result = self.run_module(self.materials.read(ex['module_sha256']), self.materials.read(ex['input_sha256']))
        actual = hashlib.sha256(encoded(result['output']).encode()).hexdigest()
        return {'candidate_id': cid, 'passed': actual == ex['output_sha256'], 'expected_output_sha256': ex['output_sha256'],
                'actual_output_sha256': actual, 'fuel_used': result['fuel_used'], 'scope': 'pure Wasm with captured input; no effects released'}

    def preflight(self, c, trace):
        sle = trace.get('result', {}).get('sle')
        if not sle:
            if trace['packet']['payload'].get('body'):
                raise ConfigError('Body task has no returned SLE candidate')
            return None
        candidate = self.candidate(sle['candidate_id'], c)
        if any(candidate[k] != trace[k] for k in ('task_id', 'plan_digest')) or candidate['trace_id'] != trace['id'] or candidate['body_sha256'] != sle['body_sha256'] or candidate['policy_digest'] != digest(self.cfg):
            raise ConfigError('Candidate subject or policy differs from the reviewed task')
        if self.head(candidate['project'], c)['head'] != candidate['expected_head']:
            raise ConfigError('Live head moved; stale candidate cannot be promoted')
        if c.execute("SELECT 1 FROM outbox WHERE project=? AND state IN ('queued','claimed','uncertain') LIMIT 1", (candidate['project'],)).fetchone():
            raise ConfigError('Previous project effects remain unsettled; reconcile before a new promotion')
        self.body(candidate['body_sha256'], c)
        self.validate_effects(candidate['effects'], candidate['data_class'])
        if any(e['connector'] not in trace['packet']['payload'].get('effect_permissions', []) for e in candidate['effects']):
            raise ConfigError('Candidate effect exceeds its approved connector grant')
        return candidate

    def promote(self, c, trace, actor, rationale):
        candidate = self.preflight(c, trace)
        if candidate is None:
            return None
        h = self.head(candidate['project'], c)
        payload = {'schema': 'sve.commit-certificate.v1', 'candidate_id': trace['result']['sle']['candidate_id'],
                   'trace_id': trace['id'], 'task_id': trace['task_id'], 'plan_digest': trace['plan_digest'],
                   'result_sha256': trace['candidate_digest'], 'evidence_digest': digest(trace['evidence']),
                   'review_digest': digest(trace['reviews']), 'policy_digest': digest(self.cfg),
                   'project': candidate['project'], 'old_head': h['head'], 'new_head': candidate['body_sha256'],
                   'generation': h['generation'] + 1, 'effects_digest': digest(candidate['effects']),
                   'accepted_by': actor, 'rationale': rationale, 'issued_at': stamp(), 'public_key': self.public}
        cert = {'payload': payload, 'signature': self.key.sign(encoded(payload).encode()).hex(), 'algorithm': 'Ed25519'}
        cert_id = digest(cert)
        c.execute('INSERT INTO certificates VALUES(?,?)', (cert_id, encoded(cert)))
        if h['generation'] == 0:
            c.execute('INSERT INTO heads VALUES(?,?,?)', (candidate['project'], candidate['body_sha256'], 1))
        else:
            updated = c.execute('UPDATE heads SET head=?,generation=? WHERE project=? AND head=? AND generation=?',
                                (candidate['body_sha256'], payload['generation'], candidate['project'], h['head'], h['generation'])).rowcount
            if updated != 1:
                raise ConfigError('Canonical compare-and-swap lost')
        for ordinal, effect in enumerate(candidate['effects']):
            eid = digest({'certificate_id': cert_id, 'ordinal': ordinal, 'effect': effect})
            c.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?,?,?)',
                      (eid, candidate['project'], payload['candidate_id'], cert_id, ordinal, 'queued', encoded(effect), None, None))
            self.event(c, eid, 'released', actor, {'certificate_id': cert_id})
        return {'certificate_id': cert_id, 'head': payload['new_head'], 'generation': payload['generation'],
                'effect_count': len(candidate['effects']), 'public_key': self.public}

    def certificate(self, id_, c=None):
        if c is None:
            with self.store.db() as con:
                return self.certificate(id_, con)
        row = c.execute('SELECT body FROM certificates WHERE id=?', (id_,)).fetchone()
        if not row:
            raise ConfigError('Unknown certificate')
        cert = json.loads(row[0])
        if digest(cert) != id_ or cert['payload']['public_key'] != self.public or cert['algorithm'] != 'Ed25519':
            raise ConfigError('Certificate content or pinned cell identity mismatch')
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(self.public)).verify(bytes.fromhex(cert['signature']), encoded(cert['payload']).encode())
        except Exception:
            raise ConfigError('Invalid commit signature') from None
        return cert

    def effects(self):
        with self.store.db() as c:
            return [self.effect(row) for row in c.execute('SELECT * FROM outbox ORDER BY rowid DESC LIMIT 200')]

    def effect(self, row):
        if row is None:
            raise ConfigError('Unknown effect')
        return {**dict(row), 'body': json.loads(row['body']), 'receipt': json.loads(row['receipt']) if row['receipt'] else None}

    def event(self, c, eid, kind, actor, detail):
        prev = c.execute('SELECT hash FROM effect_events WHERE effect_id=? ORDER BY seq DESC LIMIT 1', (eid,)).fetchone()
        event = {'effect_id': eid, 'kind': kind, 'actor': actor, 'time': stamp(), 'detail': detail,
                 'previous': prev[0] if prev else ZERO}
        event['snapshot_digest'] = digest(dict(c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone()))
        c.execute('INSERT INTO effect_events(effect_id,previous,hash,body) VALUES(?,?,?,?)',
                  (eid, event['previous'], digest(event), encoded(event)))

    def verify_effect(self, c, eid):
        prev, last = ZERO, None
        for row in c.execute('SELECT * FROM effect_events WHERE effect_id=? ORDER BY seq', (eid,)):
            event = json.loads(row['body'])
            if row['previous'] != prev or event['previous'] != prev or row['hash'] != digest(event):
                raise ConfigError('Effect journal integrity failure')
            prev, last = row['hash'], event
        current = c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone()
        if not last or not current or digest(dict(current)) != last['snapshot_digest']:
            raise ConfigError('Effect snapshot differs from its journal')

    def audit(self):
        with self.store.db() as c:
            c.execute('BEGIN')
            for row in c.execute('SELECT id FROM certificates'):
                self.certificate(row['id'], c)
            for row in c.execute('SELECT id FROM outbox'):
                self.verify_effect(c, row['id'])
            certs = [self.certificate(r['id'], c) for r in c.execute('SELECT id FROM certificates')]
            for row in c.execute('SELECT project FROM heads'):
                h = self.head(row['project'], c)
                matches = [cert for cert in certs if cert['payload']['project'] == h['project'] and cert['payload']['generation'] == h['generation'] and cert['payload']['new_head'] == h['head']]
                if len(matches) != 1:
                    raise ConfigError('Live pointer has no unique matching signed commit')
                trace = self.store._get(c, matches[0]['payload']['trace_id'])
                if trace['lifecycle'] != 'DONE' or trace.get('sle_commit',{}).get('head') != h['head']:
                    raise ConfigError('Live pointer differs from its accepted trace')
        return {'passed': True, 'scope': 'local content hashes, effect journal and pinned Ed25519 signatures; not an external witness'}

    def export(self, trace_id):
        bundle = self.store.export(trace_id)
        trace = json.loads(bundle['files']['trace.json'])
        subject = trace.get('result',{}).get('sle')
        if not subject:
            return bundle
        files = bundle['files']
        with self.store.db() as c:
            c.execute('BEGIN')
            candidate = self.candidate(subject['candidate_id'], c)
            files['sle/candidate.json'] = json.dumps(candidate,ensure_ascii=False,indent=2)+'\n'
            files['sle/body.json'] = json.dumps(self.body(candidate['body_sha256'],c),ensure_ascii=False,indent=2)+'\n'
            ex=candidate['execution']
            if ex.get('engine') == 'wasm':
                capsule = {'schema':'sve.replay-capsule.v1', 'execution':ex, 'wasm_policy':self.cfg['wasm'],
                           'module_base64':base64.b64encode(self.materials.read(ex['module_sha256'])).decode(),
                           'input_base64':base64.b64encode(self.materials.read(ex['input_sha256'])).decode(),
                           'scope':'pure Wasm replay only; no effects are released'}
                files['sle/replay-capsule.json']=json.dumps(capsule,ensure_ascii=False,indent=2)+'\n'
            if trace.get('sle_commit'):
                cert_id=trace['sle_commit']['certificate_id']
                files['sle/commit-certificate.json']=json.dumps(self.certificate(cert_id,c),ensure_ascii=False,indent=2)+'\n'
                effects=[]
                for row in c.execute('SELECT * FROM outbox WHERE certificate_id=? ORDER BY ordinal',(cert_id,)):
                    self.verify_effect(c,row['id']); effects.append(self.effect(row))
                    for event in c.execute('SELECT seq,body FROM effect_events WHERE effect_id=? ORDER BY seq',(row['id'],)):
                        files[f"sle/effect-journal/{event['seq']:08d}.json"]=event['body']+'\n'
                files['sle/effects.json']=json.dumps(effects,ensure_ascii=False,indent=2)+'\n'
        bundle['sha256']={k:hashlib.sha256(v.encode()).hexdigest() for k,v in files.items()}
        return bundle

    def dispatch(self, eid, actor):
        nonempty(actor, 'effect.actor')
        claim = uuid.uuid4().hex
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            e = self.effect(c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone())
            self.verify_effect(c, eid)
            if e['state'] != 'queued':
                raise ConfigError('Only queued effects dispatch; uncertain/claimed actions need reconciliation')
            if c.execute("SELECT 1 FROM outbox WHERE certificate_id=? AND ordinal<? AND state NOT IN ('succeeded','cancelled') LIMIT 1", (e['certificate_id'], e['ordinal'])).fetchone():
                raise ConfigError('An earlier effect in this manifest is unsettled')
            cert = self.certificate(e['certificate_id'], c)
            candidate = self.candidate(e['candidate_id'], c)
            if cert['payload']['candidate_id'] != e['candidate_id'] or cert['payload']['effects_digest'] != digest(candidate['effects']) or e['body'] != candidate['effects'][e['ordinal']] or eid != digest({'certificate_id': e['certificate_id'], 'ordinal': e['ordinal'], 'effect': e['body']}):
                raise ConfigError('Released effect differs from its signed manifest')
            trace = self.store._get(c, cert['payload']['trace_id'])
            if trace['lifecycle'] != 'DONE' or trace.get('sle_commit', {}).get('certificate_id') != e['certificate_id'] or digest(self.cfg) != cert['payload']['policy_digest']:
                raise ConfigError('Effect authority or config epoch differs from its commit')
            connector = self.cfg['effects']['connectors'][e['body']['connector']]
            self.validate_effects([e['body']], candidate['data_class'])
            token = os.getenv(connector['token_env']) if connector['token_env'] else None
            if connector['token_env'] and not token:
                raise ConfigError('Configured connector credential is missing')
            c.execute("UPDATE outbox SET state='claimed',claim=? WHERE id=?", (claim, eid))
            self.event(c, eid, 'dispatch_claimed', actor, {'claim': claim})
            c.commit()
        try:
            response = request(connector['endpoint'], token, e['body']['payload'], method='POST',
                               timeout=connector['timeout_seconds'], raw_response=True,
                               headers={'Idempotency-Key': eid, 'X-SVE-Certificate': e['certificate_id']})
            receipt = {'response_sha256': hashlib.sha256(response or b'').hexdigest(), 'delivered_at': stamp(),
                       'idempotency_key': eid, 'transport': 'HTTP successful response; application semantics remain connector responsibility'}
            state = 'succeeded'
        except (RemoteError, OSError):
            state, receipt = 'uncertain', {'reason': 'Delivery outcome unknown; inspect receiving system before retry', 'time': stamp()}
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            updated = c.execute('UPDATE outbox SET state=?,receipt=? WHERE id=? AND state=? AND claim=?',
                                (state, encoded(receipt), eid, 'claimed', claim)).rowcount
            if updated != 1:
                raise ConfigError('Delivery completed after reconciliation; inspect the receiver and effect journal')
            self.event(c, eid, state, actor, receipt); c.commit()
            return self.effect(c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone())

    def reconcile(self, eid, actor, disposition, rationale):
        nonempty(actor, 'effect.actor'); nonempty(rationale, 'effect.rationale')
        if disposition not in {'delivered', 'retry', 'cancel'}:
            raise ConfigError('Effect reconciliation requires delivered|retry|cancel')
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            e = self.effect(c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone())
            self.verify_effect(c, eid)
            if e['state'] not in {'uncertain', 'queued'}:
                raise ConfigError('Reconcile only uncertain or queued effects; running claims must first be recovered after service shutdown')
            connector = self.cfg['effects']['connectors'][e['body']['connector']]
            if disposition == 'retry' and not connector['idempotency_supported']:
                raise ConfigError('Retry requires a receiver idempotency contract; create corrective work otherwise')
            state = {'delivered': 'succeeded', 'retry': 'queued', 'cancel': 'cancelled'}[disposition]
            receipt = {'reconciled_by': actor, 'disposition': disposition, 'rationale': rationale, 'time': stamp()}
            c.execute('UPDATE outbox SET state=?,claim=NULL,receipt=? WHERE id=?', (state, encoded(receipt), eid))
            self.event(c, eid, 'human_reconciled', actor, receipt); c.commit()
            return self.effect(c.execute('SELECT * FROM outbox WHERE id=?', (eid,)).fetchone())

    def recover_claims(self):
        # Called once at cell startup, under an exclusive host process lock.
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            for row in c.execute("SELECT id FROM outbox WHERE state='claimed'").fetchall():
                self.verify_effect(c, row['id'])
                c.execute("UPDATE outbox SET state='uncertain' WHERE id=?", (row['id'],))
                self.event(c, row['id'], 'interrupted', 'cell-recovery', {'reason': 'No automatic replay'})
            c.commit()
