#!/usr/bin/env python3
"""Aggregate hard boolean + statistical gates. Anything not convincingly passing is quarantined."""
import argparse, json, pathlib, random, statistics, math
try: import yaml
except Exception: yaml=None

def degradation(b,c,direction,scale):
    raw=(c-b) if direction=='lower_is_better' else (b-c)
    return raw if scale=='absolute' else raw/max(abs(b),1e-12)

def percentile(xs,q):
    xs=sorted(xs); pos=q*(len(xs)-1); lo=int(math.floor(pos));hi=int(math.ceil(pos))
    return xs[lo] if lo==hi else xs[lo]*(hi-pos)+xs[hi]*(pos-lo)

def gate(base,cand,p,seed=1):
    n1,n2=len(base),len(cand)
    if n1<p['min_samples'] or n2<p['min_samples']: return {'status':'quarantine','reason':'insufficient_samples'}
    rng=random.Random(seed); ds=[]; it=max(500,int(p.get('bootstrap_iterations',2000)))
    for _ in range(it):
        b=statistics.mean(base[rng.randrange(n1)] for _ in range(n1));c=statistics.mean(cand[rng.randrange(n2)] for _ in range(n2));ds.append(degradation(b,c,p['direction'],p['scale']))
    alpha=1-float(p.get('confidence',.95)); upper=percentile(ds,1-alpha);obs=degradation(statistics.mean(base),statistics.mean(cand),p['direction'],p['scale'])
    ok=upper<=float(p['non_inferiority_margin'])
    return {'status':'accept' if ok else 'quarantine','reason':'non_inferiority_supported' if ok else 'inconclusive_or_regressed','observed_degradation':obs,'upper_bound':upper,'margin':p['non_inferiority_margin']}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--policy',required=True);ap.add_argument('--policy-name',required=True);ap.add_argument('--metrics',required=True);ap.add_argument('--booleans',required=True);a=ap.parse_args()
    if yaml is None: raise SystemExit('PyYAML required')
    pol=yaml.safe_load(pathlib.Path(a.policy).read_text())['policies'][a.policy_name]; metrics=json.loads(pathlib.Path(a.metrics).read_text()); booleans=json.loads(pathlib.Path(a.booleans).read_text())
    results=[]; ok=True
    for p in pol['hard_metrics']:
        m=metrics.get(p['name'])
        if not m: r={'status':'quarantine','reason':'missing_metric'}
        else:r=gate(m['baseline'],m['candidate'],p)
        r['metric']=p['name'];results.append(r);ok &= r['status']=='accept'
    for name in pol.get('required_boolean_gates',[]):
        v=bool(booleans.get(name,False)); results.append({'gate':name,'status':'accept' if v else 'quarantine'});ok &= v
    out={'decision':'accept' if ok else 'quarantine','results':results};print(json.dumps(out,indent=2))
if __name__=='__main__':main()
