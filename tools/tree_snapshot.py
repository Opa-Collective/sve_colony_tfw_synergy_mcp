#!/usr/bin/env python3
"""Create a reproducible manifest for an old/new code package so it can be ingested as food."""
import argparse, hashlib, json, pathlib, subprocess, datetime

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while True:
            b=f.read(1024*1024)
            if not b: break
            h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser();ap.add_argument('path');ap.add_argument('--out');ap.add_argument('--exclude',default='.git,target,data,__pycache__');a=ap.parse_args()
    root=pathlib.Path(a.path).resolve(); ex=set(x.strip() for x in a.exclude.split(',') if x.strip())
    files=[]
    for p in sorted(root.rglob('*')):
        if p.is_file() and not any(x in ex for x in p.relative_to(root).parts): files.append({'path':str(p.relative_to(root)),'sha256':sha(p),'bytes':p.stat().st_size})
    git={}
    try:
        git['commit']=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True,stderr=subprocess.DEVNULL).strip()
        git['dirty']=bool(subprocess.check_output(['git','-C',str(root),'status','--porcelain'],text=True,stderr=subprocess.DEVNULL).strip())
    except Exception: pass
    manifest={'schema':'sve.colony.tree-snapshot.v1','root_name':root.name,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'git':git,'files':files}
    canon=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode();manifest['tree_sha256']=hashlib.sha256(canon).hexdigest()
    out=pathlib.Path(a.out or (root.name+'.snapshot.json'));out.write_text(json.dumps(manifest,indent=2));print(out,manifest['tree_sha256'],len(files))
if __name__=='__main__':main()
