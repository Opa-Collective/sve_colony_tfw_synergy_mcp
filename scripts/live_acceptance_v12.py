"""Run actual deployed P0 checks and attach environment evidence; leaves review to owner.
No publication, external effects, model calls or automatic result acceptance.
"""
import base64
import asyncio
import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sve_runtime.config import load, load_env, ConfigError
from sve_runtime.http import request

def check(value):
    if not value:
        raise ConfigError("Actual runtime acceptance check failed; no PASS evidence attached")


async def probe_food(cfg, trace_id, material, human, *, base_url=None):
    """Read an approved deployment probe via real MCP and the human byte route."""
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client
    m = cfg['digestion']['mcp']
    base = base_url or f"http://{m['host']}:{m['port']}"
    base = base.rstrip('/')
    token = os.environ[m['private_token_env']]
    async with httpx2.AsyncClient(trust_env=False, headers={'Authorization': 'Bearer ' + token}, timeout=30) as http:
        health = await http.get(base + '/healthz'); check(health.status_code == 200)
        async with Client(streamable_http_client(base + '/mcp', http_client=http)) as client:
            catalog = await client.call_tool('food_catalog', {'trace_id': trace_id})
            check(not catalog.is_error and isinstance(catalog.structured_content, dict))
            data = catalog.structured_content
            matches = [x for x in data['items'] if x['material_sha256'] == material['sha256']]
            check(len(matches) == 1 and matches[0]['original_sha256'] == material['original_sha256'])
            bite = await client.call_tool('food_read', {'trace_id': trace_id, 'digestion_sha256': matches[0]['digestion_sha256']})
            check(not bite.is_error and bite.structured_content['chunks'])
            chunks = bite.structured_content['chunks']
            check(all(c['citation']['material_sha256'] == material['sha256'] and not c['instruction_authority'] for c in chunks))
        original = await http.get(base + '/human/trace/' + trace_id + '/original/' + material['sha256'],
                                  headers={'Authorization': 'Bearer ' + human})
        check(original.status_code == 200 and hashlib.sha256(original.content).hexdigest() == material['original_sha256'])
    return {'food_snapshot': data['snapshot_sha256'], 'original_sha256': material['original_sha256'],
            'chunk_sha256': [c['sha256'] for c in chunks], 'transport': 'Streamable HTTP',
            'human_original_byte_hash_verified': True}


def main():
    load_env(ROOT / '.env', override=True)
    cfg = load(Path(os.environ.get('SVE_CONFIG', ROOT / 'config/colony.yaml')), secrets=True)
    gates = {'runtime_contract', 'artifact_integrity', 'replay_equal', 'effect_escrow'}
    if set(cfg['colony']['required_gates']) != gates:
        raise ConfigError('Use the Contabo runtime acceptance gate preset; scientific gates need their own evidence')
    if cfg['digestion']['role'] != 'primary' or 'food-mcp' not in cfg['deployment']['profiles']:
        raise ConfigError('Use a primary runtime acceptance preset with food-mcp')
    api = cfg['gateway']['host_url'].rstrip('/')
    core = cfg['colony']['host_url'].rstrip('/')
    human = os.environ['COLONY_HUMAN_TOKEN']
    request(api + '/healthz')
    request(core + '/healthz')
    module = (ROOT / 'examples/wasm/hybrid-body.wasm').read_bytes()
    sha = hashlib.sha256(module).hexdigest()
    material = request(api + '/v1/materials/ingest', human, {'name': 'hybrid-body.wasm', 'kind': 'wasm', 'data_class': 'private', 'source': 'v1.2 release example', 'base64': base64.b64encode(module).decode()}, method='POST')
    check(material['original_sha256'] == sha)
    food = request(api + '/v1/materials/ingest', human, {'name': 'deployment-food-probe.md', 'kind': 'text', 'data_class': 'private', 'source': 'explicit v1.2 deployment probe', 'base64': base64.b64encode(b'# Food probe\nSVE v1.2 MCP reads immutable data.\n').decode()}, method='POST')
    head = request(api + '/v1/sle/head/release-acceptance', human)
    plan = {'owner': cfg['tfw']['default_owner'], 'value': 'Verify actual deployed runtime before ordinary workloads', 'constraints': ['No external effects or model calls; write only release-acceptance body'], 'acceptance_criteria': ['Actual Wasm result, byte hashes, replay and held effect boundary are evidenced'], 'verification_plan': ['Inspect result, verify body bytes, run captured pure replay and check no released effect before acceptance'], 'stop_conditions': ['Any failed check, deadline or unexpected effect stops the run'], 'sources': [sha, food['sha256']]}
    packet = {'kind': 'runtime-acceptance', 'role': 'wasm-executor', 'objective': 'Verify the deployed v1.2 food/MCP and pure Wasm runtime contract', 'priority': 10, 'complexity': 'low', 'risk': 'low', 'max_cost_usd': 1, 'payload': {'data_class': 'private', 'allow_task_spawn': False, 'food_refs': [food['sha256']], 'effect_permissions': [], 'body': {'project': 'release-acceptance', 'expected_head': head['head']}, 'execution': {'engine': 'wasm', 'module_sha256': sha, 'input': {'scope': 'actual deployed runtime acceptance'}}}}
    t = request(api + '/v1/tfw/create', human, {'plan': plan, 'packet': packet}, method='POST')
    t = request(api + '/v1/tfw/' + t['id'] + '/approve-plan', human, {'actor': plan['owner'], 'expected_revision': t['revision']}, method='POST')
    deadline = time.monotonic() + 90
    while t['lifecycle'] in {'TS_DRAFT', 'ONB'} and time.monotonic() < deadline:
        time.sleep(0.5)
        t = request(api + '/v1/tfw/' + t['id'], human)
    if t['lifecycle'] != 'RF':
        raise ConfigError('Actual run did not return RF; inspect trace, never replay it automatically')
    food_checks = asyncio.run(probe_food(cfg, t['id'], food, human))
    check(food_checks['food_snapshot'] == t['packet']['payload']['food_snapshot'])
    result = t['result']
    check(result['runtime'] == 'wasm' and result['execution']['module_sha256'] == sha)
    candidate = request(api + '/v1/sle/candidate/' + result['sle']['candidate_id'], human)
    check(candidate['effects'] == [] and result['sle']['effect_count'] == 0)
    blob = request(api + '/v1/materials/' + result['execution']['input_sha256'] + '/blob', human)
    input_bytes = base64.b64decode(blob['base64'], validate=True)
    check(hashlib.sha256(input_bytes).hexdigest() == result['execution']['input_sha256'])
    replay = request(api + '/v1/sle/replay/' + result['sle']['candidate_id'], human, {}, method='POST', timeout=cfg['wasm']['timeout_seconds'] + 10)
    check(replay['passed'])
    export = request(api + '/v1/tfw/' + t['id'] + '/export', human)
    body = json.loads(export['files']['sle/body.json'])
    check(int(body['state']['input_bytes']) == len(input_bytes))
    artifacts = []
    for a in body['outputs']:
        raw = base64.b64decode(request(api + '/v1/materials/' + a['sha256'] + '/blob', human)['base64'], validate=True)
        check(hashlib.sha256(raw).hexdigest() == a['sha256'] and len(raw) == a['size_bytes'])
        artifacts.append(a['sha256'])
    effects = request(api + '/v1/sle/effects', human)['effects']
    check(not any((e['candidate_id'] == result['sle']['candidate_id'] for e in effects)))
    check(request(api + '/v1/sle/head/release-acceptance', human)['head'] == head['head'])
    checks = {'scope': 'actual deployed pure Wasm runtime, not domain/scientific acceptance', 'caller_environment': platform.platform(), 'trace_id': t['id'], 'plan_digest': t['plan_digest'], 'candidate_digest': t['candidate_digest'], 'body_candidate_id': result['sle']['candidate_id'], 'replay': replay, 'artifact_sha256': artifacts, 'input_bytes': len(input_bytes), 'food': food_checks, 'gates': {k: True for k in sorted(gates)}}
    ref = request(core + '/v1/artifacts', human, json.dumps(checks).encode(), method='POST')['sha256']
    t = request(api + '/v1/tfw/' + t['id'] + '/evidence', human, {'actor': plan['owner'], 'expected_revision': t['revision'], 'candidate_digest': t['candidate_digest'], 'plan_digest': t['plan_digest'], 'evidence_refs': [ref], 'kind': 'environment', 'environment': 'Actual configured integration endpoint; caller ' + platform.platform(), 'gates': checks['gates'], 'rationale': 'Script checks performed on the running configured services; domain claims remain unverified'}, method='POST')
    live_gates = t.get('policy', {}).get('required_gates', [])
    next_step = ('Inspect trace and evidence; obtain a separate attributed review, then owner acceptance.'
                 if set(live_gates) == gates else
                 'Do not accept from technical checks alone; satisfy the live scientific gates and obtain a separate attributed review.')
    print(json.dumps({'trace_id': t['id'], 'lifecycle': t['lifecycle'], 'evidence_sha256': ref,
                      'live_required_gates': live_gates, 'next': next_step + ' No result was accepted by this script.'}, indent=2))
if __name__ == '__main__':
    main()
