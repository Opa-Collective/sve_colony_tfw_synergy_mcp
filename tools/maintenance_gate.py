#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,pathlib,yaml

def decision(base,cand,policy):
    reasons=[]
    checks={}
    for key,rule in policy.get('metrics',{}).items():
        b=base.get(key); c=cand.get(key)
        if b is None or c is None: checks[key]='missing'; reasons.append(f'{key}:missing'); continue
        mode=rule.get('mode','no_increase'); tol=float(rule.get('tolerance',0))
        if mode=='no_increase': passed=c <= b*(1+tol)
        elif mode=='no_decrease': passed=c >= b*(1-tol)
        elif mode=='max': passed=c <= float(rule['value'])
        else: passed=True
        checks[key]={'baseline':b,'candidate':c,'passed':passed,'mode':mode,'tolerance':tol}
        if not passed: reasons.append(f'{key}:regressed')
    return {'decision':'ACCEPT' if not reasons else 'QUARANTINE','checks':checks,'reasons':reasons}

def main():
    a=argparse.ArgumentParser();a.add_argument('--baseline',required=True);a.add_argument('--candidate',required=True);a.add_argument('--policy',default='config/maintenance.yaml');x=a.parse_args()
    base=json.loads(pathlib.Path(x.baseline).read_text());cand=json.loads(pathlib.Path(x.candidate).read_text());cfg=yaml.safe_load(pathlib.Path(x.policy).read_text());out=decision(base,cand,cfg.get('gate',{}));print(json.dumps(out,indent=2));raise SystemExit(0 if out['decision']=='ACCEPT' else 2)
if __name__=='__main__':main()
