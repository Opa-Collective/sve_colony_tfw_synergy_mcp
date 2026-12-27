#!/usr/bin/env python3
"""Generic S3-compatible food lake helper.

Works with MEGA S4, MinIO, B2 S3, AWS S3, etc. via endpoint URL.
Modes:
  push          upload local file/tree under prefix, preserving relative paths
  pull-ingest   download objects under prefix to a temporary directory and feed Colony

Sensitive food should be client-side encrypted if the storage provider is not end-to-end/zero-knowledge.
"""
import argparse, os, pathlib, subprocess, tempfile
try:
    import boto3
except Exception:
    boto3=None

def client(endpoint,region,ak,sk):
    if boto3 is None: raise SystemExit('boto3 required: pip install boto3')
    return boto3.client('s3',endpoint_url=endpoint,region_name=region,aws_access_key_id=ak,aws_secret_access_key=sk)

def iter_files(root):
    root=pathlib.Path(root)
    if root.is_file(): yield root,root.name; return
    for p in root.rglob('*'):
        if p.is_file() and '.git' not in p.parts: yield p,str(p.relative_to(root))

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('mode',choices=['push','pull-ingest']); ap.add_argument('--path'); ap.add_argument('--bucket',default=os.getenv('S3_BUCKET')); ap.add_argument('--prefix',default=os.getenv('S3_FOOD_PREFIX','food/inbox')); ap.add_argument('--endpoint-url',default=os.getenv('S3_ENDPOINT_URL')); ap.add_argument('--region',default=os.getenv('S3_REGION','us-east-1')); ap.add_argument('--access-key',default=os.getenv('S3_ACCESS_KEY_ID')); ap.add_argument('--secret-key',default=os.getenv('S3_SECRET_ACCESS_KEY')); ap.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080')); ap.add_argument('--token',default=os.getenv('COLONY_API_TOKEN')); ap.add_argument('--tag',action='append',default=[]); a=ap.parse_args()
    if not all([a.bucket,a.endpoint_url,a.access_key,a.secret_key]): raise SystemExit('S3 bucket/endpoint/access/secret required')
    s3=client(a.endpoint_url,a.region,a.access_key,a.secret_key)
    prefix=a.prefix.strip('/')
    if a.mode=='push':
        if not a.path: raise SystemExit('--path required for push')
        for p,rel in iter_files(a.path):
            key=f'{prefix}/{rel}'.replace('\\','/')
            s3.upload_file(str(p),a.bucket,key)
            print(f's3://{a.bucket}/{key}')
        return
    if not a.token: raise SystemExit('COLONY_API_TOKEN required for pull-ingest')
    with tempfile.TemporaryDirectory(prefix='colony-s3-food-') as td:
        token=None
        while True:
            kw={'Bucket':a.bucket,'Prefix':prefix+'/' }
            if token: kw['ContinuationToken']=token
            r=s3.list_objects_v2(**kw)
            for obj in r.get('Contents',[]):
                key=obj['Key']; rel=key[len(prefix)+1:]
                if not rel: continue
                dst=pathlib.Path(td)/rel; dst.parent.mkdir(parents=True,exist_ok=True); s3.download_file(a.bucket,key,str(dst))
                cmd=['python3',str(pathlib.Path(__file__).with_name('food_ingest.py')),'--api',a.api,'--token',a.token,'--path',str(dst),'--tag','s3-food']
                for tag in a.tag: cmd += ['--tag',tag]
                subprocess.run(cmd,check=True)
            if not r.get('IsTruncated'): break
            token=r.get('NextContinuationToken')
