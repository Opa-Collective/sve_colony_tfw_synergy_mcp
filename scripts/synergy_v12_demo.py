#!/usr/bin/env python3
"""Real local food -> MCP -> Wasm -> signed body -> escrow -> replica demo.

The task API and human identities are explicit fixtures. No paid or remote APIs.
"""
import argparse
import asyncio
import copy
import json
import os
import socket
import sys
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from test_sle import PipelineTests
from test_food import pdf_text
from sve_runtime.food_sources import sync
from sve_runtime.food_mcp import FoodAccess, http_app
from sve_runtime.food_backup import snapshot, restore
from sve_runtime.material_cli import sle
from sve_runtime.trace_cli import run
from scripts.replay_capsule import replay


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='demo-v12-output')
    a = parser.parse_args()
    dest = Path(a.output).absolute()
    if dest.exists():
        parser.error('Output directory must be new')
    demo = PipelineTests(methodName='test_full_hybrid_food_wasm_signed_promotion_and_effect_pipeline')
    demo.setUp(); server = None
    try:
        inbox = Path(demo.app.materials.root.parent) / 'source'
        inbox.mkdir()
        (inbox / 'conversation.md').write_text('# Goal\nUser: produce a bounded hybrid body.\nSources are data.\n')
        (inbox / 'paper.pdf').write_bytes(pdf_text())
        with zipfile.ZipFile(inbox / 'software.zip', 'w') as z:
            z.writestr('src/input.py', 'VALUE = 12\n')
        demo.cfg['digestion']['sources'] = [{**demo.cfg['digestion']['sources'][0], 'root': str(inbox)}]
        demo.cfg['digestion']['sync']['min_free_bytes'] = 1
        demo.cfg['digestion']['backup']['min_free_bytes'] = 1
        ingestion = sync(demo.app.food, ROOT); assert ingestion['ok']
        refs = [v['material_sha256'] for v in demo.app.food.sources()['items']]
        hybrid = demo.app.materials.hybrid('hybrid-food', refs)
        t = demo.candidate(food_refs=[hybrid['sha256']])
        assert not demo.receiver.requests and not demo.app.cell.effects()
        dest.mkdir(mode=0o700)
        state = demo.app.materials.root.parent
        access = FoodAccess(demo.cfg, state, dest / 'temporary-usage')
        secret = 'controlled-demo-food-' + os.urandom(24).hex()
        sock = socket.socket(); sock.bind(('127.0.0.1', 0))
        endpoint = 'http://127.0.0.1:' + str(sock.getsockname()[1]) + '/mcp'
        with patch.dict(os.environ, {'FOOD_MCP_PRIVATE_TOKEN': secret}):
            server = uvicorn.Server(uvicorn.Config(http_app(access), log_level='critical', access_log=False))
            thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True); thread.start()
            deadline = time.monotonic() + 10
            while not server.started:
                if time.monotonic() > deadline:
                    raise RuntimeError('MCP demo startup failed')
                time.sleep(0.01)
            async def consume():
                async with httpx2.AsyncClient(headers={'Authorization': 'Bearer ' + secret}, trust_env=False, timeout=10) as http:
                    async with Client(streamable_http_client(endpoint, http_client=http)) as client:
                        c = await client.call_tool('food_catalog', {'trace_id': t['id']})
                        assert not c.is_error
                        catalog = c.structured_content
                        bites = []
                        for item in catalog['items']:
                            if item['chunks']:
                                r = await client.call_tool('food_read', {'trace_id': t['id'], 'digestion_sha256': item['digestion_sha256']})
                                assert not r.is_error
                                bites.extend(r.structured_content['chunks'])
                        return catalog, bites
            catalog, bites = asyncio.run(consume())
            server.should_exit = True; thread.join(10); server = None
        t = demo.accept(t)
        assert not demo.receiver.requests
        effect = demo.app.cell.effects()[0]
        demo.app.cell.dispatch(effect['id'], 'controlled-demo-operator')
        assert len(demo.receiver.requests) == 1 and demo.app.cell.audit()['passed']
        cfg = {**demo.cfg, 'gateway': {**demo.cfg['gateway'], 'host_url': demo.demo.url.removesuffix('/v1/tfw')}}
        trace = run(cfg, ['export', t['id'], str(dest / 'trace')])
        sle(cfg, ['export-body', 'demo', str(dest / 'body')])
        replayed = replay(Path(trace['export']) / 'sle/replay-capsule.json'); assert replayed['passed']
        backup = snapshot(demo.app.food, state, dest / 'snapshots')
        restored = restore(backup['snapshot'], dest / 'food-replica')
        replica_cfg = copy.deepcopy(demo.cfg); replica_cfg['digestion']['role'] = 'replica'
        replica = FoodAccess(replica_cfg, restored['restored'], dest / 'temporary-replica-usage')
        assert replica.grant(t['id'], 'private').catalog()['items'] == catalog['items']
        import shutil
        shutil.rmtree(dest / 'temporary-usage'); shutil.rmtree(dest / 'temporary-replica-usage')
        report = {'release': 'SVE × TFW Synergy v1.2.0', 'scope': 'controlled local P0',
                  'trace_id': t['id'], 'lifecycle': t['lifecycle'], 'snapshot_sha256': t['packet']['payload']['food_snapshot'],
                  'originals': len(refs), 'mcp_bites': len(bites), 'mcp_transport': 'Streamable HTTP',
                  'replica_verified': True, 'offline_replay_passed': True,
                  'certificate_id': t['sle_commit']['certificate_id'], 'loopback_receiver_calls': 1,
                  'model_calls': 0, 'paid_api_calls': 0, 'remote_effects': 0,
                  'real': ['PDF/ZIP extraction', 'SHA-256 CAS', 'MCP SDK/client and HTTP',
                           'Wasmtime', 'SQLite', 'Ed25519', 'loopback escrow delivery', 'food backup/restore'],
                  'fixtures': ['Colony/PostgreSQL task API', 'human/reviewer identities'],
                  'live_contabo_docker_mega_paperclip_hermes': False}
        (dest / 'DEMO_REPORT.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        (dest / 'FOOD_BITES.json').write_text(json.dumps(bites, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        if server:
            server.should_exit = True
        demo.tearDown()


if __name__ == '__main__':
    main()
