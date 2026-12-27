#!/usr/bin/env python3
"""Ingest heterogeneous files as immutable food.
PDF text extraction uses pdftotext when available; no OCR is attempted.
The original binary is always uploaded first. Extracted text is a separate food source.
"""
import argparse, hashlib, json, mimetypes, pathlib, subprocess, sys
import urllib.request

TEXT_EXT={'.md','.txt','.rs','.py','.m','.tex','.toml','.yaml','.yml','.json','.sql','.wit','.tla','.cfg','.sh','.html','.js','.css','.csv'}

def req(url, token, data, ctype):
    r=urllib.request.Request(url,data=data,headers={'Authorization':f'Bearer {token}','Content-Type':ctype},method='POST')
    with urllib.request.urlopen(r,timeout=120) as x:return x.read().decode()

def ingest_file(api,token,p,tags):
    b=p.read_bytes(); sha=hashlib.sha256(b).hexdigest();
    media=mimetypes.guess_type(str(p))[0] or 'application/octet-stream'
    req(api+'/v1/artifacts',token,b,media)
    reg={'name':p.name,'media_type':media,'origin':str(p),'artifact_sha':sha,'tags':tags+['original-binary'],'metadata':{'bytes':len(b)}}
    req(api+'/v1/food/register',token,json.dumps(reg).encode(),'application/json')
    if p.suffix.lower() in TEXT_EXT:
        text=b.decode('utf-8','replace')
        payload={'name':p.name,'media_type':mimetypes.guess_type(str(p))[0] or 'text/plain','origin':str(p),'text':text,'tags':tags+['text']}
        print(req(api+'/v1/food/text',token,json.dumps(payload).encode(),'application/json'))
    elif p.suffix.lower()=='.pdf':
        try:
            out=subprocess.check_output(['pdftotext','-layout',str(p),'-'],stderr=subprocess.DEVNULL,timeout=300).decode('utf-8','replace')
            if out.strip():
                payload={'name':p.name+'.txt','media_type':'text/plain','origin':str(p),'text':out,'tags':tags+['pdf-extracted']}
                print(req(api+'/v1/food/text',token,json.dumps(payload).encode(),'application/json'))
            else: print(f'PDF stored but no text extracted (possible scan): {p}',file=sys.stderr)
        except Exception as e: print(f'PDF stored; extraction unavailable for {p}: {e}',file=sys.stderr)
    else:
        print(json.dumps({'stored_binary':str(p),'sha256':sha}))

def main():
    a=argparse.ArgumentParser();a.add_argument('--api',required=True);a.add_argument('--token',required=True);a.add_argument('--path',required=True);a.add_argument('--tag',action='append',default=[]);a.add_argument('--exclude',default='.git,target,data');args=a.parse_args()
    root=pathlib.Path(args.path); ex=set(x.strip() for x in args.exclude.split(',') if x.strip())
    files=[root] if root.is_file() else [p for p in root.rglob('*') if p.is_file() and not any(part in ex for part in p.relative_to(root).parts)]
    for p in files:
        try:ingest_file(args.api.rstrip('/'),args.token,p,args.tag)
        except Exception as e:print(f'ERROR {p}: {e}',file=sys.stderr)
if __name__=='__main__':main()
