#!/usr/bin/env python3
"""Poll `role=consortium` tasks and run the multi-model panel automatically."""
import argparse,json,os,subprocess,time,urllib.request,pathlib

def post(url,token,obj):
    data=json.dumps(obj).encode(); req=urllib.request.Request(url,data=data,headers={'Authorization':f'Bearer {token}','Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=120) as r:
            if r.status==204:return None
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code==204:return None
        raise

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--once',action='store_true');ap.add_argument('--config',default=os.getenv('COLONY_CONSORTIUM_CONFIG','config/consortium.yaml'));a=ap.parse_args()
    api=os.getenv('COLONY_API_URL','http://127.0.0.1:8080').rstrip('/'); token=os.environ['COLONY_API_TOKEN']; wid=os.getenv('COLONY_WORKER_ID','consortium-worker-1')
    tool=pathlib.Path(__file__).with_name('consortium_review.py')
    while True:
        task=post(api+'/v1/tasks/lease',token,{'worker_id':wid,'lease_seconds':1800,'roles':['consortium']})
        if not task:
            if a.once:return
            time.sleep(2);continue
        env=os.environ.copy();env['COLONY_WORKER_ID']=wid
        cmd=['python3',str(tool),'--task-id',task['id'],'--config',a.config,'--api',api,'--token',token,'--worker-id',wid]
        try: subprocess.run(cmd,check=True,env=env)
        except Exception as e:
            # leave lease to expire rather than fabricating a decision
            print(f'consortium failed for {task["id"]}: {e}',flush=True)
        if a.once:return
if __name__=='__main__':main()
