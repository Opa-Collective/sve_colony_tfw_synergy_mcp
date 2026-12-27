#!/usr/bin/env python3
"""Run against a real started deployment; local-model task only, no cloud billing."""
import json, os, sys, time, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sve_runtime.config import load, load_env, enabled
from sve_runtime.http import RemoteError, request

root = Path(__file__).resolve().parent.parent
load_env(root / '.env')
cfg = load(root / 'config/colony.yaml', secrets=True)
api = cfg['colony']['host_url']
token = os.environ['COLONY_API_TOKEN']
if not any(enabled(cfg, m) and cfg['models'][m]['data_class'] == 'private' for m in cfg['roles']['digestor']['models']):
    raise SystemExit('Configure a private digestor model before live smoke')
assert request(api + '/healthz')['ok']
id_ = str(uuid.uuid4())
packet = {'id':id_, 'kind':'v1-live-smoke', 'role':'digestor', 'objective':'Return a short proposal listing two checks needed before accepting a code change. Do not call tools.', 'complexity':'low', 'risk':'low', 'priority':0, 'max_cost_usd':1, 'payload':{'data_class':'private','allow_task_spawn':False}}
if cfg['tfw']['enabled']:
    human = os.environ['COLONY_HUMAN_TOKEN']
    gateway = cfg['gateway']['host_url']
    plan = {'owner': cfg['tfw']['default_owner'], 'value': 'Verify the configured local inference and durable trace path',
            'constraints': ['No external providers or tools', 'Advisory result only'],
            'acceptance_criteria': ['Local response and stored artifact, with authority checks still enforced'],
            'verification_plan': ['Live HTTP/SQLite task path; no claimed scientific evidence'],
            'stop_conditions': ['No private model', 'Scope or budget exceeded']}
    trace = request(gateway+'/v1/tfw/create',human,{'plan':plan,'packet':packet},method='POST')
    trace = request(gateway+'/v1/tfw/'+trace['id']+'/approve-plan',human,{'actor':plan['owner'],'expected_revision':trace['revision']},method='POST')
    packet = trace['packet']
else:
    request(api+'/v1/tasks',token,packet,method='POST')
replayed = request(api+'/v1/tasks',token,packet,method='POST')
assert replayed['replayed']
deadline = time.monotonic()+240
while time.monotonic()<deadline:
    task=request(api+'/v1/tasks/'+id_,token)
    if task['status'] in ('needs_human','quarantined'):
        break
    time.sleep(2)
else:
    raise SystemExit('Task timed out; inspect logs and live lease before retry')
if task['status'] != 'needs_human' or not task['result'].get('proposal'):
    raise SystemExit('Real inference did not finish: '+json.dumps(task['result']))
for credential, expected in [(token,403),(os.environ['COLONY_HUMAN_TOKEN'],409)]:
    try:
        request(api+'/v1/decisions/'+id_+'/resolve',credential,{'actor':'live-smoke','decision':'approve','rationale':'Should be refused: no hard evidence'},method='POST')
    except RemoteError as e:
        assert e.status==expected, (e.status,expected)
    else:
        raise AssertionError('Evidence/authority check was bypassed')
print(json.dumps({'ok':True,'task_id':id_,'status':task['status'],'artifact_sha256':task['result']['result_artifact_sha256'],'checks':['real local inference','artifact stored','task idempotency','worker approval refused','human approval without evidence refused']},indent=2))
