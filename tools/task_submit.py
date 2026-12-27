#!/usr/bin/env python3
import argparse, json, os, urllib.request, pathlib
try:
    import yaml
except Exception:
    yaml=None

def post(url, token, obj):
    data=json.dumps(obj).encode()
    r=urllib.request.Request(url,data=data,headers={'Authorization':f'Bearer {token}','Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(r,timeout=60) as x:return json.loads(x.read())

def main():
    a=argparse.ArgumentParser();a.add_argument('packet',nargs='+');a.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080'));a.add_argument('--token',default=os.getenv('COLONY_API_TOKEN'));args=a.parse_args()
    if not args.token: raise SystemExit('COLONY_API_TOKEN required')
    for f in args.packet:
        p=pathlib.Path(f); text=p.read_text()
        if p.suffix in {'.yaml','.yml'}:
            if yaml is None: raise SystemExit('PyYAML required for YAML work packets')
            obj=yaml.safe_load(text)
        else: obj=json.loads(text)
        print(json.dumps(post(args.api.rstrip('/')+'/v1/tasks',args.token,obj),indent=2))
if __name__=='__main__':main()
