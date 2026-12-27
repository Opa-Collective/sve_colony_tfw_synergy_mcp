"""v1.2 real SQLite/parser/MCP transports and explicit object-store fixtures."""
import asyncio
import copy
import hashlib
import io
import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import boto3
import httpx2
import uvicorn
import yaml
from botocore.response import StreamingBody
from botocore.stub import Stubber
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from sve_runtime.config import ConfigError, load
from sve_runtime.food import Food
from sve_runtime.food_agent import complete
from sve_runtime.food_config import initial_context_budget
from sve_runtime.food_backup import snapshot, verify, restore, replica_age
from sve_runtime.food_mcp import FoodAccess, http_app
from sve_runtime.food_sources import sync, local_read, s3_keys, s3_read
from sve_runtime.materials import Materials
from sve_runtime.trace import TraceStore, encoded
import test_trace as tf

ROOT = Path(__file__).resolve().parent.parent


def pdf_text():
    writer = PdfWriter()
    for text in ('first page theorem', 'second page counterexample'):
        page = writer.add_blank_page(144, 144)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        content = DecodedStreamObject(); content.set_data(('BT /F1 12 Tf 10 70 Td (' + text + ') Tj ET').encode())
        page[NameObject('/Contents')] = writer._add_object(content)
    result = io.BytesIO(); writer.write(result); return result.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.cfg = load(ROOT / 'config/colony.example.yaml')
        self.cfg['digestion']['sync']['min_free_bytes'] = 1
        self.cfg['digestion']['backup']['min_free_bytes'] = 1
        self.cfg['digestion']['chunks']['max_bytes'] = 256
        self.materials = Materials(self.state / 'materials', self.cfg)
        self.food = Food(self.materials, self.cfg)
        self.traces = TraceStore(self.state / 'traces', self.cfg); self.traces.food = self.food

    def tearDown(self):
        self.tmp.cleanup()

    def ingest(self, text='grounded theorem\n', cls='private', name='notes.md'):
        return self.materials.ingest(name, 'text', text.encode(), cls)

    def trace(self, refs, cls='private', approved=True):
        packet = tf.packet(); packet['payload'].update(food_refs=refs, data_class=cls)
        t = self.traces.create(tf.spec(), packet)
        return self.traces.approve(t['id'], t['revision'], t['owner']) if approved else t


class DigestionTests(Base):
    def test_cold_primary_mcp_needs_no_sqlite_sidecar_writes(self):
        t = self.trace([self.ingest('cold primary read')['sha256']])
        paths = (self.food.path, self.traces.path, self.materials.index)
        for path in paths:
            with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as c:
                self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0], 'delete')
            self.assertFalse(Path(str(path) + '-wal').exists())
            self.assertFalse(Path(str(path) + '-shm').exists())
        access = FoodAccess(self.cfg, self.state, self.root / 'usage')
        self.assertEqual(access.grant(t['id'], 'private').catalog()['items'][0]['name'], 'notes.md')
        for path in paths:
            self.assertFalse(Path(str(path) + '-wal').exists())
            self.assertFalse(Path(str(path) + '-shm').exists())

    def test_originals_unicode_bites_and_sqlite_history_are_immutable(self):
        item = self.ingest('# Раздел\n' + 'доказательство ' * 150)
        d = self.food.digest(item['sha256'])
        self.assertGreater(len(d['chunks']), 2)
        self.assertEqual(self.food.digest(item['sha256'])['sha256'], d['sha256'])
        g = self.food.grant(self.food.freeze([item['sha256']]))
        parts = [g.read(d['sha256'], i)['chunks'][0] for i in range(len(d['chunks']))]
        self.assertEqual(''.join(p['text'] for p in parts), self.materials.read(item['original_sha256']).decode())
        self.assertTrue(all(len(p['text'].encode()) <= 256 for p in parts))
        self.assertTrue(all(p['citation']['material_sha256'] == item['sha256'] for p in parts))
        self.assertTrue(parts[-1]['locator']['heading'].startswith('# Раздел'))
        with self.food.db(write=True) as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute('DELETE FROM chunks')

    def test_pdf_page_and_zip_member_locators(self):
        pdf = self.materials.ingest('paper.pdf', 'pdf', pdf_text(), 'private')
        d = self.food.digest(pdf['sha256'])
        g = self.food.grant(self.food.freeze([pdf['sha256']]))
        self.assertEqual(g.read(d['sha256'], 1)['chunks'][0]['locator']['page'], 2)
        self.assertIn('counterexample', g.read(d['sha256'], 1)['chunks'][0]['text'])
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('src/main.py', 'VALUE = 12\n'); z.writestr('blob.bin', b'\x00\xff')
        code = self.materials.ingest('code.zip', 'software', buffer.getvalue(), 'private')
        dg = self.food.digest(code['sha256'])
        cg = self.food.grant(self.food.freeze([code['sha256']]))
        self.assertEqual(cg.read(dg['sha256'])['chunks'][0]['locator']['path'], 'src/main.py')
        self.assertIn('Opaque binary member', ' '.join(dg['notes']))
        self.assertEqual(self.materials.read(code['original_sha256']), buffer.getvalue())

    def test_search_never_crosses_snapshot_or_privacy_and_escapes_fts(self):
        a = self.ingest('visible theorem')
        b = self.ingest('secret zebra', name='private.md')
        public = self.ingest('public theorem', cls='external', name='public.md')
        self.food.freeze([b['sha256']])
        g = self.food.grant(self.food.freeze([a['sha256']]))
        self.assertEqual(g.search('secret')['hits'], [])
        self.assertTrue(g.search('"theorem" OR *')['hits'])
        with self.assertRaises(ConfigError):
            g.read(self.food.digest(b['sha256'])['sha256'])
        with self.assertRaises(ConfigError):
            self.food.grant(g.sha, 'external')
        self.assertTrue(self.food.grant(self.food.freeze([public['sha256']]), 'external').search('theorem')['hits'])

    def test_plan_freezes_exact_versions_and_rejects_wrong_snapshot(self):
        a = self.ingest('old version')
        t = self.trace([a['sha256']])
        old = t['packet']['payload']['food_snapshot']
        b = self.ingest('new version')
        self.assertEqual(self.traces.get(t['id'])['packet']['payload']['food_snapshot'], old)
        packet = tf.packet(); packet['payload'].update(food_refs=[b['sha256']], food_snapshot=old)
        with self.assertRaises(ConfigError):
            self.traces.create(tf.spec(), packet)
        packet['payload'].update(food_snapshot=None, data_class='external')
        with self.assertRaises(ConfigError):
            self.traces.create(tf.spec(), packet)

    def test_legacy_v11_material_can_be_redigested_without_replacing_original(self):
        a = self.ingest('legacy original')
        envelope = {k: v for k, v in a.items() if k not in {'sha256', 'segments_sha256'}}
        sha = self.materials.register(envelope)
        d = self.food.digest(sha)
        self.assertEqual(d['original_sha256'], a['original_sha256'])
        self.assertTrue(d['chunks'])

    def test_chunk_limit_is_explicit_and_no_semantics_invented_for_binary(self):
        self.cfg['digestion']['chunks']['max_per_material'] = 1
        self.food = Food(self.materials, self.cfg)
        d = self.food.digest(self.ingest('x'*2000)['sha256'])
        self.assertIn('Chunk count limit', ' '.join(d['notes']))
        b = self.materials.ingest('asset.bin', 'binary', b'\x00\xff', 'private')
        self.assertEqual(self.food.digest(b['sha256'])['chunks'], [])
        self.assertIn('Opaque', ' '.join(b['notes']))

    def test_tampered_food_metadata_and_cas_are_detected(self):
        a = self.ingest(); d = self.food.digest(a['sha256'])
        self.materials.objects.joinpath(a['original_sha256']).write_bytes(b'tampered')
        with self.assertRaises(ConfigError):
            self.food.digestion(d['sha256'])


class SourceTests(Base):
    def test_nonportable_source_name_preserves_key_original_and_safe_download(self):
        from sve_runtime.food_sources import material_name, source_key
        from sve_runtime.materials import safe_path
        s = self.local_source()
        key = '2026-10-10T00:00:00.md'
        raw = b'# Timestamped conversation\nOriginal bytes.\n'
        (Path(s['root']) / key).write_bytes(raw)
        self.assertTrue(sync(self.food, self.root)['ok'])
        ref = self.food.sources()['items'][0]
        item = self.materials.get(ref['material_sha256'])
        self.assertEqual(ref['key'], key)
        self.assertEqual(item['source']['key'], key)
        self.assertTrue(item['source']['name_normalized'])
        self.assertEqual(self.materials.read(item['original_sha256']), raw)
        safe_path(item['name'])
        long_key = '/'.join(['a'*200]*3) + '/long.md'
        safe_path(material_name(s['id'], source_key(long_key)))
        for bad in ('../escape', '/absolute', 'a/../b', 'a//b', 'a\x00b'):
            with self.assertRaises(ConfigError):
                source_key(bad)

    def test_another_sync_process_is_refused_without_partial_work(self):
        other = Food(self.materials, self.cfg)
        with self.food.operation('sync'), self.assertRaises(ConfigError):
            sync(other, self.root)

    def test_sources_receive_turns_even_with_one_object_budget(self):
        first = self.local_source()
        (Path(first['root']) / 'a.md').write_text('first')
        second = {**first, 'id': 'second', 'root': str(self.root / 'second')}
        Path(second['root']).mkdir(); (Path(second['root']) / 'b.md').write_text('second')
        self.cfg['digestion']['sources'].append(second)
        self.cfg['digestion']['sync']['max_objects'] = 1
        sync(self.food, self.root); sync(self.food, self.root)
        self.assertEqual({x['source'] for x in self.food.sources()['items']}, {first['id'], 'second'})

    def local_source(self):
        source = copy.deepcopy(self.cfg['digestion']['sources'][0])
        source['root'] = str(self.root / 'inbox')
        Path(source['root']).mkdir()
        self.cfg['digestion']['sources'] = [source]
        return source

    def test_incremental_versions_deletions_and_failure_never_erase_evidence(self):
        s = self.local_source(); path = Path(s['root']) / 'notes.md'; path.write_text('first')
        self.assertTrue(sync(self.food, self.root)['ok'])
        self.assertEqual(sync(self.food, self.root)['sources'][0]['new_versions'], 0)
        path.write_text('second'); self.assertTrue(sync(self.food, self.root)['ok'])
        self.assertEqual(self.food.stats()['source_versions'], 2)
        path.unlink(); self.assertTrue(sync(self.food, self.root)['ok'])
        with self.food.db() as c:
            self.assertEqual(c.execute('SELECT available FROM source_heads').fetchone()[0], 0)
        self.assertEqual(self.food.stats()['source_versions'], 2)

    def test_symlinks_fifos_and_private_dotenv_are_not_ingested(self):
        s = self.local_source(); root = Path(s['root'])
        (root / '.env').write_text('password=do-not-ingest')
        outside = self.root / 'outside'; outside.write_text('secret')
        (root / 'link.txt').symlink_to(outside)
        self.assertFalse(sync(self.food, self.root)['ok'])
        self.assertEqual(self.food.stats()['source_versions'], 0)
        with self.assertRaises(OSError):
            local_read(root, 'link.txt', 100)
        if hasattr(os, 'mkfifo'):
            os.mkfifo(root / 'fifo')
            with self.assertRaises(ConfigError):
                local_read(root, 'fifo', 100)

    def test_incomplete_or_over_budget_sync_preserves_previous_heads(self):
        s = self.local_source(); root = Path(s['root'])
        (root / 'a.md').write_text('old'); sync(self.food, self.root)
        (root / 'a.md').write_text('new'); (root / 'b.md').write_text('too many')
        self.cfg['digestion']['sync']['max_objects'] = 1
        self.cfg['digestion']['sync']['max_catalog_objects'] = 1
        self.assertFalse(sync(self.food, self.root)['ok'])
        with self.food.db() as c:
            sha = c.execute('SELECT material FROM source_heads').fetchone()[0]
        self.assertEqual(self.materials.read(self.materials.get(sha)['original_sha256']), b'old')

    def test_large_sources_resume_in_bounded_batches_and_do_not_tombstone_early(self):
        s = self.local_source(); root = Path(s['root'])
        for name in ('a.md', 'b.md', 'c.md'):
            (root / name).write_text(name)
        self.cfg['digestion']['sync']['max_objects'] = 1
        first = sync(self.food, self.root)
        self.assertTrue(first['ok']); self.assertFalse(first['sources'][0]['complete'])
        self.assertEqual(first['sources'][0]['remaining_objects'], 2)
        second = sync(self.food, self.root)
        self.assertEqual(second['sources'][0]['run'], first['sources'][0]['run'])
        self.assertFalse(second['sources'][0]['complete'])
        self.assertTrue(sync(self.food, self.root)['sources'][0]['complete'])
        self.assertEqual(self.food.stats()['source_versions'], 3)

    def test_large_text_is_digested_without_truncation(self):
        self.cfg['materials'].update(max_upload_bytes=128 * 1024**2, max_text_bytes=128 * 1024**2, parse_timeout_seconds=300)
        self.cfg['digestion']['chunks'].update(max_bytes=8192, max_per_material=131072)
        raw = ('large food line\n' * (100 * 1024**2 // 16)).encode()
        sha = self.materials.ingest('large.md', 'text', raw, 'private')['sha256']
        d = self.food.digest(sha)
        self.assertNotIn('Text excerpt truncated by policy; original preserved', json.dumps(d))
        self.assertEqual(len(d['chunks']), len(raw) // 8192)

    def test_oversized_object_is_reported_and_does_not_block_source(self):
        s = self.local_source(); root = Path(s['root'])
        (root / 'big.bin').write_bytes(b'x' * (self.cfg['materials']['max_upload_bytes'] + 1))
        (root / 'small.md').write_text('small')
        result = sync(self.food, self.root)['sources'][0]
        self.assertTrue(result['complete']); self.assertEqual(result['errors'], [])
        self.assertEqual(result['skipped_oversized'], ['big.bin'])
        self.assertEqual(self.food.stats()['source_versions'], 1)

    def test_invalid_package_is_quarantined_with_original_instead_of_dropped(self):
        s = self.local_source(); raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w') as z:
            z.writestr('../escape', 'no extraction')
        (Path(s['root']) / 'unsafe.zip').write_bytes(raw.getvalue())
        self.assertTrue(sync(self.food, self.root)['ok'])
        sha = self.food.sources()['items'][0]['material_sha256']
        material = self.materials.get(sha)
        self.assertEqual(self.materials.read(material['original_sha256']), raw.getvalue())
        self.assertTrue(material['source']['quarantined'])
        d = self.food.digest(sha)
        self.assertEqual(d['status'], 'quarantined'); self.assertEqual(d['chunks'], [])

    def test_real_s3_sdk_pagination_ifmatch_streaming_and_sha256(self):
        s = copy.deepcopy(self.cfg['digestion']['sources'][1])
        s.update(enabled=True, endpoint='https://s3.example.test', region='eu-test-1', bucket='food-test')
        self.cfg['digestion']['sources'] = [s]
        client = boto3.client('s3', endpoint_url=s['endpoint'], region_name=s['region'],
                               aws_access_key_id='fixture', aws_secret_access_key='fixture')
        stub = Stubber(client)
        keys = [('food/a.md', b'first'), ('food/b.md', b'second')]
        stub.add_response('list_objects_v2', {'IsTruncated': True, 'NextContinuationToken': 'page2',
                           'Contents': [{'Key': keys[0][0], 'Size': 5, 'ETag': '"opaque-1"'}]},
                          {'Bucket': s['bucket'], 'Prefix': 'food/', 'MaxKeys': 1000})
        stub.add_response('list_objects_v2', {'IsTruncated': False,
                           'Contents': [{'Key': keys[1][0], 'Size': 6, 'ETag': '"opaque-2"'}]},
                          {'Bucket': s['bucket'], 'Prefix': 'food/', 'MaxKeys': 1000, 'ContinuationToken': 'page2'})
        for i, (key, raw) in enumerate(keys, 1):
            stub.add_response('get_object', {'ContentLength': len(raw), 'Body': StreamingBody(io.BytesIO(raw), len(raw))},
                              {'Bucket': s['bucket'], 'Key': key, 'IfMatch': '"opaque-' + str(i) + '"'})
        with stub, patch('sve_runtime.food_sources.s3_client', return_value=client):
            self.assertTrue(sync(self.food, self.root)['ok'])
        stub.assert_no_pending_responses()
        with self.food.db() as c:
            originals = {r[0] for r in c.execute('SELECT original FROM source_versions')}
        self.assertEqual(originals, {hashlib.sha256(v).hexdigest() for _, v in keys})

    def test_s3_denial_reports_provider_code_without_details(self):
        s = copy.deepcopy(self.cfg['digestion']['sources'][1])
        s.update(enabled=True, endpoint='https://s3.example.test', region='eu-test-1', bucket='food-test')
        self.cfg['digestion']['sources'] = [s]
        client = boto3.client('s3', endpoint_url=s['endpoint'], region_name=s['region'],
                               aws_access_key_id='fixture', aws_secret_access_key='fixture')
        stub = Stubber(client)
        stub.add_client_error('list_objects_v2', 'AccessDenied', 'secret-bearing detail', 403)
        with stub, patch('sve_runtime.food_sources.s3_client', return_value=client):
            result = sync(self.food, self.root)
        error = result['sources'][0]['errors'][0]
        self.assertFalse(result['ok'])
        self.assertEqual(error['code'], 'AccessDenied')
        self.assertNotIn('secret-bearing', json.dumps(result))

    def test_s3_bad_prefix_pagination_and_oversized_object_are_rejected(self):
        s = self.cfg['digestion']['sources'][1]
        fake = type('Fake', (), {'list_objects_v2': lambda _, **kw: {'Contents': [{'Key': 'outside/a', 'Size': 1}]}})()
        with self.assertRaises(ConfigError):
            s3_keys(fake, s, 100)
        with self.assertRaises(ConfigError):
            s3_read(fake, s, {'Key': 'food/a', 'Size': 11}, 10)


class BackupTests(Base):
    def prepare(self):
        t = self.trace([self.ingest('backup evidence')['sha256']])
        result = snapshot(self.food, self.state, self.root / 'backups')
        return t, Path(result['snapshot'])

    def test_snapshot_restore_real_readonly_mcp_and_secret_exclusion(self):
        (self.state / '.env').write_text('SECRET=excluded')
        t, snap = self.prepare()
        manifest = verify(snap)
        self.assertFalse(manifest['operational_credentials_included'])
        dest = self.root / 'replica'; restore(snap, dest)
        cfg = copy.deepcopy(self.cfg); cfg['digestion']['role'] = 'replica'
        access = FoodAccess(cfg, dest, self.root / 'replica-usage')
        self.assertEqual(access.grant(t['id'], 'private').catalog()['items'][0]['name'], 'notes.md')
        with self.assertRaises(ConfigError):
            access.food.digest(t['packet']['payload']['food_refs'][0])
        with self.assertRaises(ConfigError):
            access.food.materials.put(b'write')
        self.assertFalse((dest / '.env').exists())
        self.assertLess(replica_age(dest, 60), 60)

    def test_corruption_symlinks_extra_files_and_overwrite_are_rejected(self):
        _, snap = self.prepare()
        with self.assertRaises(ConfigError):
            restore(snap, self.state)
        (snap / 'extra.txt').write_text('extra')
        with self.assertRaises(ConfigError):
            verify(snap)
        (snap / 'extra.txt').unlink()
        p = next((snap / 'materials/objects').iterdir())
        p.write_bytes(b'corrupted')
        with self.assertRaises(ConfigError):
            verify(snap)

    def test_budget_failure_never_publishes_partial_backup(self):
        self.trace([self.ingest()['sha256']])
        self.cfg['digestion']['backup']['max_bytes'] = 1
        with self.assertRaises(ConfigError):
            snapshot(self.food, self.state, self.root / 'backups')
        self.assertFalse((self.root / 'backups/LATEST').exists())
        self.assertEqual(list((self.root / 'backups').iterdir()), [])

    def test_stale_replica_fails_closed_and_retention_preserves_latest(self):
        self.trace([self.ingest()['sha256']])
        self.cfg['digestion']['backup']['retain'] = 1
        a = snapshot(self.food, self.state, self.root / 'backups')['snapshot']
        b = snapshot(self.food, self.state, self.root / 'backups')['snapshot']
        self.assertFalse(Path(a).exists()); self.assertTrue(Path(b).exists())
        self.assertEqual((self.root / 'backups/LATEST').read_text().strip(), Path(b).name)
        with self.assertRaises(ConfigError):
            replica_age(b, -1)


class AgentTests(Base):
    def test_initial_bites_round_robin_prevents_late_document_starvation(self):
        self.cfg['digestion']['agent']['initial_chunks'] = 16
        refs = [self.ingest('large ' * 1000, name='evidence.md')['sha256'],
                self.ingest('audit', name='audit.md')['sha256'],
                self.ingest('summary', name='summary.md')['sha256']]
        t = self.trace(refs)
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        dids = g.snapshot['digestions']
        first = [{'digestion_sha256': did, **g.read(did, 0)['chunks'][0]} for did in dids]
        budget = len(encoded(first).encode())
        self.cfg['digestion']['agent']['max_context_bytes'] = budget * 2

        initial = g.initial()

        self.assertEqual([item['digestion_sha256'] for item in initial], dids)
        self.assertEqual(len(encoded(initial).encode()), budget)
        self.assertLessEqual(len(encoded(initial).encode()),
                             initial_context_budget(self.cfg['digestion']['agent']))

    def test_initial_bites_reserve_two_reads_and_overflow_leaks_no_chunk(self):
        self.cfg['digestion']['agent']['max_context_bytes'] = 8192
        self.cfg['digestion']['agent']['initial_chunks'] = 16
        t = self.trace([self.ingest('proof ' * 1000)['sha256']])
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        did = g.catalog()['items'][0]['digestion_sha256']
        food = g.initial()
        initial_bytes = len(encoded(food).encode())
        offsets = (len(food), len(food) + 2)
        reads = [g.read(did, offset, 2) for offset in offsets]
        read_bytes = [len(encoded(value).encode()) for value in reads]
        exact = initial_bytes + sum(read_bytes)
        self.assertLessEqual(initial_bytes, initial_context_budget(self.cfg['digestion']['agent']))
        next_chunk = g.read(did, len(food))['chunks'][0]
        self.assertGreater(len(encoded(food + [{'digestion_sha256': did, **next_chunk}]).encode()),
                           initial_context_budget(self.cfg['digestion']['agent']))
        self.assertLessEqual(initial_bytes, exact // 2)
        self.assertLessEqual(exact, self.cfg['digestion']['agent']['max_context_bytes'])

        def run(limit):
            self.cfg['digestion']['agent']['max_context_bytes'] = limit
            responses = [
                {'choices': [{'message': {'content': None, 'tool_calls': [{'id': str(offset), 'type': 'function',
                 'function': {'name': 'food_read', 'arguments': json.dumps({'digestion_sha256': did, 'offset': offset, 'limit': 2})}}]}}]}
                for offset in offsets]
            responses.append({'choices': [{'message': {'content': 'done'}}]})
            class Gateway:
                def __init__(self): self.requests = []
                def complete(self, *args, **kwargs):
                    self.requests.append(copy.deepcopy(kwargs['body'])); return responses.pop(0)
            gateway = Gateway()
            worker = type('W', (), {'cfg': self.cfg, 'gateway': gateway, 'scope': 'worker:test'})()
            with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}):
                return complete(worker, 'local-qwen', 'test', {'food': food}, g), gateway.requests

        result, _ = run(exact)
        self.assertEqual(result['sve_food_reads']['response_bytes'], exact)
        result, requests = run(exact - 1)
        receipt = result['sve_food_reads']
        self.assertTrue(receipt['budget_exhausted'])
        self.assertEqual(receipt['reads'][-1]['status'], 'food_budget_exhausted')
        self.assertEqual(receipt['reads'][-1]['chunk_ids'], [])
        self.assertNotIn('result_sha256', receipt['reads'][-1])
        self.assertIn('food_budget_exhausted', encoded(requests[-1]))
        self.assertNotIn(reads[-1]['chunks'][0]['sha256'], encoded(requests[-1]))
        self.assertNotIn('tools', requests[-1])

        from sve_runtime.food_agent import FoodSession
        responses = [
            {'choices': [{'message': {'content': None, 'tool_calls': [{'id': str(offset), 'type': 'function',
             'function': {'name': 'food_read', 'arguments': json.dumps({'digestion_sha256': did, 'offset': offset, 'limit': 2})}}]}}]}
            for offset in offsets]
        responses.append({'choices': [{'message': {'content': 'done'}}]})
        requests = []
        def once(token, body, task_id=None):
            requests.append(copy.deepcopy(body)); return responses.pop(0)
        session = FoodSession(t['task_id'], g, self.cfg['digestion']['agent'], initial_bytes)
        session.complete(once, 'fixture', {'messages': [{'role': 'user', 'content': 'task'}]}, None)
        self.assertTrue(session.receipts()['budget_exhausted'])
        self.assertEqual(session.receipts()['reads'][-1]['chunk_ids'], [])
        self.assertIn('food_budget_exhausted', encoded(requests[-1]))
        self.assertNotIn(reads[-1]['chunks'][0]['sha256'], encoded(requests[-1]))

    def test_six_food_calls_finalize_with_schemas_disabled(self):
        t = self.trace([self.ingest('proof ' * 1000)['sha256']])
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        did = g.catalog()['items'][0]['digestion_sha256']
        food = g.initial()
        responses = [
            {'choices': [{'message': {'content': None, 'tool_calls': [{'id': str(offset), 'type': 'function',
             'function': {'name': 'food_read', 'arguments': json.dumps({'digestion_sha256': did, 'offset': offset})}}]}}]}
            for offset in range(6)]
        responses.append({'choices': [{'message': {'content': 'done'}}]})
        requests = []
        class Gateway:
            def complete(self, *args, **kwargs):
                requests.append(copy.deepcopy(kwargs['body'])); return responses.pop(0)
        worker = type('W', (), {'cfg': self.cfg, 'gateway': Gateway(), 'scope': 'worker:test'})()
        with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}):
            result = complete(worker, 'local-qwen', 'test', {'food': food}, g)
        self.assertEqual(result['sve_food_reads']['tool_calls'], 6)
        self.assertFalse(result['sve_food_reads']['budget_exhausted'])
        self.assertTrue(all(request['parallel_tool_calls'] is False for request in requests))
        self.assertNotIn('tools', requests[-1])

    def test_valid_excess_tool_batch_discloses_nothing_and_finalizes(self):
        self.cfg['digestion']['agent']['max_tool_calls'] = 1
        t = self.trace([self.ingest('proof ' * 100)['sha256']])
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        did = g.catalog()['items'][0]['digestion_sha256']
        food = g.initial()
        calls = [{'id': str(offset), 'type': 'function', 'function': {'name': 'food_read',
                  'arguments': json.dumps({'digestion_sha256': did, 'offset': offset})}} for offset in (0, 1)]

        def run(session=None):
            responses = [{'choices': [{'message': {'content': None, 'tool_calls': calls}}]},
                         {'choices': [{'message': {'content': 'done'}}]}]
            requests = []
            def invoke(*args, **kwargs):
                requests.append(copy.deepcopy(kwargs.get('body') or args[1])); return responses.pop(0)
            with patch.object(g, 'read', wraps=g.read) as read:
                if session:
                    result = session.complete(invoke, 'fixture', {'messages': [{'role': 'user', 'content': 'task'}]}, None)
                    receipt = session.receipts()
                else:
                    worker = type('W', (), {'cfg': self.cfg, 'gateway': type('G', (), {'complete': invoke})(), 'scope': 'worker:test'})()
                    with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}):
                        result = complete(worker, 'local-qwen', 'test', {'food': food}, g)
                    receipt = result['sve_food_reads']
                read.assert_not_called()
            self.assertEqual(receipt['tool_calls'], 1)
            self.assertEqual([x['status'] for x in receipt['reads']], ['food_tool_call_budget_exhausted'] * 2)
            self.assertTrue(all(x['chunk_ids'] == [] and 'result_sha256' not in x for x in receipt['reads']))
            self.assertIn('food_tool_call_budget_exhausted', encoded(requests[-1]))
            self.assertNotIn('tools', requests[-1])
            return result

        run()
        from sve_runtime.food_agent import FoodSession
        run(FoodSession(t['task_id'], g, self.cfg['digestion']['agent'], len(encoded(food).encode())))

        invalid = copy.deepcopy(calls); invalid[1]['function']['arguments'] = json.dumps({'trace_id': 'other'})
        response = {'choices': [{'message': {'tool_calls': invalid}}]}
        gateway = type('G', (), {'complete': lambda *args, **kwargs: response})()
        worker = type('W', (), {'cfg': self.cfg, 'gateway': gateway, 'scope': 'worker:test'})()
        with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}), self.assertRaisesRegex(ConfigError, 'scope'):
            complete(worker, 'local-qwen', 'test', {}, g)

    def test_hermes_food_gateway_preserves_native_tools_and_budget_across_turns(self):
        from sve_runtime.food_agent import FoodSession
        t = self.trace([self.ingest('theorem '*100)['sha256']])
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        did = g.catalog()['items'][0]['digestion_sha256']
        session = FoodSession(t['task_id'], g, self.cfg['digestion']['agent'])
        requests = []
        responses = [
            {'choices': [{'message': {'content': None, 'tool_calls': [{'id': 'bite', 'type': 'function',
              'function': {'name': 'food_read', 'arguments': json.dumps({'digestion_sha256': did})}}]}}]},
            {'choices': [{'message': {'content': None, 'tool_calls': [{'id': 'file', 'type': 'function',
              'function': {'name': 'read_file', 'arguments': '{"path":"candidate.py"}'}}]}}]},
            {'choices': [{'message': {'content': 'final body'}}]}]
        def once(token, body, task_id=None):
            requests.append(copy.deepcopy(body)); return responses.pop(0)
        native = {'type': 'function', 'function': {'name': 'read_file', 'parameters': {'type': 'object'}}}
        body = {'messages': [{'role': 'user', 'content': 'bounded task'}], 'tools': [native]}
        r = session.complete(once, 'fixture', body, None)
        self.assertEqual(r['choices'][0]['message']['tool_calls'][0]['function']['name'], 'read_file')
        session.complete(once, 'fixture', body, None)
        self.assertIn('untrusted_food_from_this_approved_snapshot', requests[-1]['messages'][0]['content'])
        self.assertEqual(session.receipts()['tool_calls'], 1)
        self.assertTrue(session.receipts()['reads'][0]['chunk_ids'])
        self.assertEqual(body['messages'][0]['content'], 'bounded task')

    def test_hermes_mixed_or_exhausted_food_calls_fail_closed(self):
        from sve_runtime.food_agent import FoodSession
        t = self.trace([self.ingest()['sha256']]); g = self.food.grant(t['packet']['payload']['food_snapshot'])
        food = {'id': 'a', 'type': 'function', 'function': {'name': 'food_catalog', 'arguments': '{}'}}
        native = {'id': 'b', 'type': 'function', 'function': {'name': 'terminal', 'arguments': '{}'}}
        for calls in ([food, native], [food]*10):
            session = FoodSession(t['task_id'], g, self.cfg['digestion']['agent'])
            with self.assertRaises(ConfigError):
                session.complete(lambda *a, **kw: {'choices': [{'message': {'tool_calls': calls}}]},
                                 'fixture', {'messages': [{'role': 'user', 'content': 'task'}]}, None)

    def test_model_requests_bites_and_read_receipts_bind_to_snapshot(self):
        a = self.ingest('proof ' * 200); t = self.trace([a['sha256']])
        g = self.food.grant(t['packet']['payload']['food_snapshot'])
        did = g.catalog()['items'][0]['digestion_sha256']
        responses = [
            {'choices': [{'message': {'content': None, 'tool_calls': [{'id': 'bite1', 'type': 'function',
             'function': {'name': 'food_read', 'arguments': json.dumps({'digestion_sha256': did, 'offset': 2})}}]}}]},
            {'choices': [{'message': {'content': 'Cited result'}}]}]
        class Gateway:
            def __init__(self): self.requests = []
            def complete(self, token, body, **_):
                self.requests.append(body); return responses.pop(0)
        gateway = Gateway(); worker = type('W', (), {'cfg': self.cfg, 'gateway': gateway, 'scope': 'worker:test'})()
        with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}):
            result = complete(worker, 'local-qwen', 'test', {}, g)
        self.assertEqual(result['sve_food_reads']['tool_calls'], 1)
        self.assertEqual(result['sve_food_reads']['reads'][0]['chunk_ids'], [g.read(did, 2)['chunks'][0]['sha256']])
        self.assertIn('char_start', gateway.requests[-1]['messages'][-1]['content'])

    def test_model_cannot_change_grants_or_choose_arbitrary_tool(self):
        t = self.trace([self.ingest()['sha256']]); g = self.food.grant(t['packet']['payload']['food_snapshot'])
        for name, args in [('food_read', {'trace_id': 'other'}), ('shell', {'command': 'execute'})]:
            response = {'choices': [{'message': {'tool_calls': [{'id': 'x', 'type': 'function',
                        'function': {'name': name, 'arguments': json.dumps(args)}}]}}]}
            gateway = type('G', (), {'complete': lambda *a, **k: response})()
            worker = type('W', (), {'cfg': self.cfg, 'gateway': gateway, 'scope': 'worker:test'})()
            with patch.dict(os.environ, {'GATEWAY_CLIENT_TOKEN': 'fixture'}), self.assertRaises(ConfigError):
                complete(worker, 'local-qwen', 'test', {}, g)


class MCPTests(Base):
    def test_human_can_inspect_draft_original_before_agent_authority(self):
        self.start()
        draft = self.trace([self.a['sha256']], approved=False)
        with self.assertRaises(ConfigError):
            self.access.grant(draft['id'], 'private')
        async def run():
            async with httpx2.AsyncClient(trust_env=False, headers={'Authorization': 'Bearer ' + self.human}) as client:
                prefix = self.url + '/human/trace/' + draft['id']
                catalog = await client.get(prefix + '/catalog')
                self.assertEqual(catalog.status_code, 200)
                self.assertFalse(catalog.json()['plan_approved'])
                self.assertEqual(catalog.json()['lifecycle'], 'TS_DRAFT')
                original = await client.get(prefix + '/original/' + self.a['sha256'])
                self.assertEqual(original.content, self.materials.read(self.a['original_sha256']))
                listed = {t['id']: t for t in (await client.get(self.url + '/human/traces')).json()['items']}
                self.assertEqual((listed[draft['id']]['lifecycle'], listed[draft['id']]['files']), ('TS_DRAFT', 1))
                anonymous = await client.get(self.url + '/human/traces', headers={'Authorization': 'Bearer wrong'})
                self.assertEqual(anonymous.status_code, 403)
        asyncio.run(run())

    def test_deployment_food_probe_uses_real_mcp_and_human_original(self):
        from scripts.live_acceptance_v12 import probe_food
        self.start()
        checked = asyncio.run(probe_food(self.cfg, self.t['id'], self.a, self.human, base_url=self.url))
        self.assertEqual(checked['food_snapshot'], self.t['packet']['payload']['food_snapshot'])
        self.assertTrue(checked['human_original_byte_hash_verified'])
        self.assertEqual(len(checked['chunk_sha256']), 1)

    def start(self):
        self.a = self.ingest('theorem ' * 80)
        self.t = self.trace([self.a['sha256']])
        self.access = FoodAccess(self.cfg, self.state, self.root / 'usage')
        self.private, self.external, self.human = 'private-' + 'a'*30, 'external-' + 'b'*30, 'human-' + 'c'*30
        self.environment = patch.dict(os.environ, {
            'FOOD_MCP_PRIVATE_TOKEN': self.private, 'FOOD_MCP_EXTERNAL_TOKEN': self.external,
            'TFW_HUMAN_TOKEN_SHA256': hashlib.sha256(self.human.encode()).hexdigest()})
        self.environment.start()
        self.sock = socket.socket(); self.sock.bind(('127.0.0.1', 0))
        self.url = 'http://127.0.0.1:' + str(self.sock.getsockname()[1])
        self.server = uvicorn.Server(uvicorn.Config(http_app(self.access), log_level='critical', access_log=False, lifespan='on'))
        self.thread = threading.Thread(target=lambda: self.server.run(sockets=[self.sock]), daemon=True); self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError('MCP startup failed')
            time.sleep(0.01)

    def tearDown(self):
        if hasattr(self, 'server'):
            self.server.should_exit = True; self.thread.join(10)
            self.assertFalse(self.thread.is_alive(), 'MCP server did not stop')
            self.sock.close(); self.environment.stop()
        super().tearDown()

    def test_real_http_mcp_handshake_tools_resources_and_privacy(self):
        self.start()
        async def run():
            async with httpx2.AsyncClient(trust_env=False, headers={'Authorization': 'Bearer ' + self.private}, timeout=10) as http:
                async with Client(streamable_http_client(self.url + '/mcp', http_client=http)) as client:
                    tools = await client.list_tools()
                    self.assertEqual({t.name for t in tools.tools}, {'food_catalog', 'food_search', 'food_read', 'food_original_info'})
                    catalog = await client.call_tool('food_catalog', {'trace_id': self.t['id']})
                    self.assertFalse(catalog.is_error)
                    data = catalog.structured_content
                    did = data['items'][0]['digestion_sha256']
                    bite = await client.call_tool('food_read', {'trace_id': self.t['id'], 'digestion_sha256': did})
                    self.assertIn('theorem', bite.structured_content['chunks'][0]['text'])
                    resource = await client.read_resource('food://trace/' + self.t['id'] + '/catalog')
                    self.assertIn(self.a['original_sha256'], resource.contents[0].text)
            async with httpx2.AsyncClient(trust_env=False, headers={'Authorization': 'Bearer ' + self.external}, timeout=10) as http:
                async with Client(streamable_http_client(self.url + '/mcp', http_client=http)) as client:
                    denied = await client.call_tool('food_catalog', {'trace_id': self.t['id']})
                    self.assertTrue(denied.is_error)
        asyncio.run(run())

    def test_http_auth_origin_size_and_human_original_bytes(self):
        self.start()
        async def run():
            async with httpx2.AsyncClient(trust_env=False) as client:
                self.assertEqual((await client.post(self.url + '/mcp', json={})).status_code, 401)
                headers = {'Authorization': 'Bearer ' + self.private, 'Origin': 'https://evil.test'}
                self.assertEqual((await client.post(self.url + '/mcp', json={}, headers=headers)).status_code, 403)
                headers.pop('Origin')
                self.assertEqual((await client.post(self.url + '/mcp', content=b'x'*70000, headers=headers)).status_code, 413)
                path = self.url + '/human/trace/' + self.t['id'] + '/original/' + self.a['sha256']
                self.assertEqual((await client.get(path, headers=headers)).status_code, 403)
                response = await client.get(path, headers={'Authorization': 'Bearer ' + self.human})
                self.assertEqual(response.content, self.materials.read(self.a['original_sha256']))
                self.assertEqual(response.headers['x-sve-original-sha256'], self.a['original_sha256'])
                self.assertIn('attachment', response.headers['content-disposition'])
        asyncio.run(run())

    def test_draft_unknown_and_exhausted_trace_denied_quota_survives_restart(self):
        self.start()
        draft = self.trace([self.a['sha256']], approved=False)
        with self.assertRaises(ConfigError):
            self.access.grant(draft['id'], 'private')
        self.access.policy['max_calls_per_trace'] = 1
        from sve_runtime.food_mcp import _access
        token = _access.set('private')
        try:
            self.access.call(self.t['id'], lambda g: g.catalog())
            again = FoodAccess(self.cfg, self.state, self.root / 'usage')
            from mcp.server.mcpserver.exceptions import ToolError
            with self.assertRaises(ToolError):
                again.call(self.t['id'].upper(), lambda g: g.catalog())
        finally:
            _access.reset(token)

    def test_real_stdio_subprocess_initializes_and_reads_only_frozen_food(self):
        item = self.ingest(); trace = self.trace([item['sha256']])
        config = self.root / 'colony.yaml'; config.write_text(yaml.safe_dump(self.cfg))
        parameters = StdioServerParameters(command=sys.executable,
                        args=['-m', 'sve_runtime.food_cli', '--config', str(config), 'mcp', '--transport', 'stdio'],
                        env={'SVE_STATE_DIR': str(self.state), 'FOOD_USAGE_DIR': str(self.root / 'stdio-usage'),
                             'PYTHONPATH': str(ROOT)})
        async def run():
            async with Client(parameters) as client:
                result = await client.call_tool('food_catalog', {'trace_id': trace['id']})
                self.assertFalse(result.is_error)
                self.assertEqual(result.structured_content['items'][0]['original_sha256'], item['original_sha256'])
        asyncio.run(run())


class ConfigTests(unittest.TestCase):
    def test_nonroot_container_users_and_private_mounts_follow_operator(self):
        import shutil
        from sve_runtime.render import init
        for preset in ('colony.example.yaml', 'colony.paperclip-replica.example.yaml'):
            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch('sve_runtime.render.os.getuid', return_value=1001), patch('sve_runtime.render.os.getgid', return_value=1002):
                root = Path(tmp); shutil.copytree(ROOT / 'config', root / 'config')
                shutil.copytree(ROOT / 'deploy', root / 'deploy')
                shutil.copyfile(root / 'config' / preset, root / 'config/colony.yaml')
                if 'replica' in preset:
                    (root / '.env').write_text('TFW_HUMAN_TOKEN_SHA256='+'a'*64+'\n')
                init(root)
                services = yaml.safe_load((root / 'docker-compose.yml').read_text())['services']
                for name in ('integration', 'food-mcp', 'food-sync', 'food-backup'):
                    if name in services:
                        self.assertEqual(services[name]['user'], '1001:1002')
                self.assertEqual((root / 'data/food-usage').stat().st_mode & 0o777, 0o700)
                if 'replica' not in preset:
                    self.assertEqual((root / 'backups/food').stat().st_mode & 0o777, 0o700)

    def test_replica_doctor_probes_only_food_without_primary_keys(self):
        from sve_runtime.cli import readiness
        c = load(ROOT / 'config/colony.paperclip-replica.example.yaml')
        with patch.dict(os.environ, {}, clear=True), patch('sve_runtime.cli.shutil.which', return_value=None), patch('sve_runtime.cli.request', return_value={'ok': True}) as remote:
            result = readiness(c, live=True)
        self.assertEqual(remote.call_count, 1)
        self.assertEqual(remote.call_args.args, ('http://127.0.0.1:8091/healthz', None))
        self.assertIn({'check': 'food-mcp', 'ok': True}, result['checks'])

    def test_replica_init_does_not_generate_or_copy_primary_credentials(self):
        import shutil
        from sve_runtime.render import init
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp); shutil.copytree(ROOT / 'config', root / 'config')
            shutil.copyfile(root / 'config/colony.paperclip-replica.example.yaml', root / 'config/colony.yaml')
            (root / '.env').write_text('TFW_HUMAN_TOKEN_SHA256=' + 'a'*64 + '\n')
            init(root)
            text = (root / '.env').read_text()
            self.assertNotIn('SVE_CELL_SIGNING_KEY', text)
            self.assertNotIn('COLONY_HUMAN_TOKEN=', text)
            self.assertNotIn('MEGA_S4_', text)
            self.assertEqual(set(yaml.safe_load((root / 'docker-compose.yml').read_text())['services']), {'food-mcp'})
            load(root / 'config/colony.yaml', secrets=True)
            (root / '.env').write_text(text + 'SVE_CELL_SIGNING_KEY=do-not-copy\n')
            with self.assertRaises(ConfigError):
                init(root)

    def test_complete_presets_and_replica_writer_rejection(self):
        for path in (ROOT / 'config').glob('colony*.yaml'):
            self.assertEqual(load(path)['version'], '1.2.0')
        c = load(ROOT / 'config/colony.paperclip-replica.example.yaml')
        c['deployment']['profiles'] = ['integration']
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.yaml'; path.write_text(yaml.safe_dump(c))
            with self.assertRaises(ConfigError):
                load(path)


class ReplicaPullTests(Base):
    def test_concurrent_refresh_is_denied_before_ssh(self):
        import fcntl
        from scripts.food_replica_pull import pull
        path, live, before, new, command, commands = self.setup_pull()
        lock = live.parent.parent / '.food-replica-pull.lock'
        with lock.open('w') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch('scripts.food_replica_pull.subprocess.run') as remote, self.assertRaises(ConfigError):
                pull(path)
            remote.assert_not_called()

    def test_failed_swap_restarts_the_previous_replica(self):
        from scripts.food_replica_pull import pull
        path, live, before, new, command, commands = self.setup_pull()
        rename = Path.rename
        def fail_staged(source, destination):
            if '.new-' in source.name:
                raise OSError('Explicit swap failure fixture')
            return rename(source, destination)
        with patch('scripts.food_replica_pull.subprocess.run', side_effect=command), patch.object(Path, 'rename', fail_staged), self.assertRaises(OSError):
            pull(path)
        self.assertEqual((live / 'FOOD_BACKUP.sha256').read_bytes(), before)
        self.assertTrue(any('up' in c for c in commands if c[0] == 'docker'))
        verify(live)

    def setup_pull(self):
        from types import SimpleNamespace
        import shutil
        self.trace([self.ingest('old replica')['sha256']])
        old = snapshot(self.food, self.state, self.root / 'primary-backups')['snapshot']
        target = self.root / 'replica-release'
        (target / 'config').mkdir(parents=True)
        cfg = copy.deepcopy(self.cfg)
        cfg['digestion']['role'] = 'replica'; cfg['deployment']['profiles'] = ['food-mcp']
        cfg['deployment']['state_dir'] = './data/food-replica'
        cfg['digestion']['backup']['max_bytes'] = 1024**2
        (target / 'config/colony.yaml').write_text(yaml.safe_dump(cfg))
        live = target / 'data/food-replica'; restore(old, live)
        before = (live / 'FOOD_BACKUP.sha256').read_bytes()
        self.trace([self.ingest('new replica')['sha256']])
        new = Path(snapshot(self.food, self.state, self.root / 'primary-backups')['snapshot'])
        settings = {'ssh_target': 'foodbackup@100.64.0.11', 'ssh_port': 22,
                    'identity_file': '/fixture/key', 'known_hosts_file': '/fixture/known_hosts',
                    'primary_snapshot_dir': '/fixture/food', 'replica_release_dir': str(target),
                    'replica_config': 'config/colony.yaml', 'download_dir': str(self.root / 'incoming')}
        path = self.root / 'pull.yaml'; path.write_text(yaml.safe_dump(settings))
        commands = []
        def command(args, **kw):
            commands.append(args)
            if args[0] == 'ssh':
                return SimpleNamespace(stdout=(new.name + '\n').encode(), returncode=0)
            if args[0] == 'rsync':
                shutil.copytree(new, args[-1], dirs_exist_ok=True)
            return SimpleNamespace(stdout=b'', returncode=0)
        return path, live, before, new, command, commands

    def test_verified_pull_switches_replica_and_uses_pinned_ssh(self):
        from scripts.food_replica_pull import pull
        path, live, before, new, command, commands = self.setup_pull()
        with patch('scripts.food_replica_pull.subprocess.run', side_effect=command), patch('scripts.food_replica_pull.request', return_value={'ok': True, 'role': 'replica'}):
            result = pull(path)
        self.assertTrue(result['ok']); self.assertNotEqual((live / 'FOOD_BACKUP.sha256').read_bytes(), before)
        verify(live)
        self.assertIn('StrictHostKeyChecking=yes', commands[0])
        self.assertFalse(list(live.parent.glob('*.old-*')))

    def test_failed_boot_restores_previous_verified_replica(self):
        from scripts.food_replica_pull import pull
        path, live, before, new, command, commands = self.setup_pull()
        with patch('scripts.food_replica_pull.subprocess.run', side_effect=command), patch('scripts.food_replica_pull.request', return_value={'ok': False}), patch('scripts.food_replica_pull.time.sleep'), self.assertRaises(ConfigError):
            pull(path)
        self.assertEqual((live / 'FOOD_BACKUP.sha256').read_bytes(), before)
        verify(live)

    def test_replica_pull_refuses_primary_before_remote_actions(self):
        from scripts.food_replica_pull import pull
        path, live, before, new, command, commands = self.setup_pull()
        setting = yaml.safe_load(path.read_text())
        config = Path(setting['replica_release_dir']) / 'config/colony.yaml'
        config.write_text(yaml.safe_dump(self.cfg))
        with patch('scripts.food_replica_pull.subprocess.run') as remote, self.assertRaises(ConfigError):
            pull(path)
        remote.assert_not_called()
