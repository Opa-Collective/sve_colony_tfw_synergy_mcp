#!/usr/bin/env python3
"""Janitor/Optimizer ant: measure bloat, propose simplification; never silently changes canonical code."""
from __future__ import annotations
import argparse,json,os,pathlib,urllib.request,yaml
from code_health import snapshot

def post(url,token,obj):
    data=json.dumps(obj).encode();req=urllib.request.Request(url,data=data,headers={'Authorization':f'Bearer {token}','Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=90) as r:return json.loads(r.read())

def main():
    a=argparse.ArgumentParser();a.add_argument('cmd',choices=['scan','submit']);a.add_argument('--path',default='.');a.add_argument('--config',default='config/maintenance.yaml');a.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080'));a.add_argument('--token',default=os.getenv('COLONY_API_TOKEN'));x=a.parse_args()
    cfg=yaml.safe_load(pathlib.Path(x.config).read_text());s=snapshot(x.path);print(json.dumps(s,indent=2))
    if x.cmd=='scan':return
    if not x.token:raise SystemExit('COLONY_API_TOKEN required for submit')
    p=pathlib.Path(x.path).resolve(); objective=(cfg.get('role') or {}).get('objective','Simplify this repository without changing intended behavior or weakening tests.')
    payload={'repo_relpath':cfg.get('repo_relpath') or p.name,'health_snapshot':s,'constraints':cfg.get('constraints',[]),'acceptance':cfg.get('acceptance',[]),'janitor_contract':{'semantic_change':'forbidden_by_default','test_weakening':'forbidden','new_dependency':'requires_explicit_justification','delete_history':'forbidden'}}
    wp={'kind':'maintenance-simplification','role':'janitor','objective':objective,'complexity':cfg.get('complexity','normal'),'risk':cfg.get('risk','medium'),'priority':int(cfg.get('priority',-5)),'payload':payload,'max_cost_usd':float(cfg.get('max_cost_usd',3.0))}
    print(json.dumps(post(x.api.rstrip('/')+'/v1/tasks',x.token,wp),indent=2))
if __name__=='__main__':main()
