#!/usr/bin/env python3
"""Create a consortium review task after hard/executable gates have produced evidence."""
import argparse,json,os,urllib.request

def post(url,token,obj):
    data=json.dumps(obj).encode(); req=urllib.request.Request(url,data=data,headers={'Authorization':f'Bearer {token}','Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=60) as r:return json.loads(r.read())

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--objective',required=True);ap.add_argument('--source',action='append',default=[]);ap.add_argument('--gate-status',choices=['pass','fail','unknown'],default='unknown');ap.add_argument('--evidence-ref',action='append',default=[]);ap.add_argument('--risk',choices=['low','medium','high','critical'],default='medium');ap.add_argument('--complexity',choices=['trivial','low','normal','high','extreme'],default='high');ap.add_argument('--max-cost-usd',type=float,default=25.0);ap.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080'));ap.add_argument('--token',default=os.getenv('COLONY_API_TOKEN'));a=ap.parse_args()
    if not a.token:raise SystemExit('COLONY_API_TOKEN required')
    obj={'kind':'candidate_review','role':'consortium','objective':a.objective,'sources':a.source,'allowed_tools':['llm_gateway','read_evidence'],'forbidden_tools':['modify_candidate','deploy','promote'],'complexity':a.complexity,'risk':a.risk,'acceptance':['independent model-family reviews','blind adjudication','human decision packet'],'payload':{'hard_gates':{'status':a.gate_status,'refs':a.evidence_ref}},'max_cost_usd':a.max_cost_usd}
    print(json.dumps(post(a.api.rstrip('/')+'/v1/tasks',a.token,obj),indent=2))
if __name__=='__main__':main()
