#!/usr/bin/env python3
"""Offline replay of a captured pure Wasm run; releases no external actions."""
import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from sve_runtime.config import ConfigError
from sve_runtime.sandbox import isolated
from sve_runtime.trace import digest, encoded


def replay(path):
    cap=json.loads(Path(path).read_text())
    if cap.get('schema')!='sve.replay-capsule.v1' or digest(cap['wasm_policy'])!=cap['execution']['policy_digest']:
        raise ConfigError('Capsule policy checksum mismatch')
    for label,field in (('module','module_sha256'),('input','input_sha256')):
        raw=base64.b64decode(cap[label+'_base64'],validate=True)
        if hashlib.sha256(raw).hexdigest()!=cap['execution'][field]:
            raise ConfigError('Capsule '+label+' checksum mismatch')
    result=isolated('wasm',{'module':cap['module_base64'],'input':cap['input_base64']},cap['wasm_policy'])
    actual=hashlib.sha256(encoded(result['output']).encode()).hexdigest()
    return {'passed':actual==cap['execution']['output_sha256'], 'output_sha256':actual, 'scope':'pure Wasm; no effect authority'}


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('capsule'); a=p.parse_args()
    result=replay(a.capsule); print(json.dumps(result,indent=2)); raise SystemExit(0 if result['passed'] else 1)
