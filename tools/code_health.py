#!/usr/bin/env python3
"""Dependency-free repository/body-mass snapshot. It is a smell detector, not a quality oracle."""
from __future__ import annotations
import argparse, collections, json, pathlib, re, tomllib
CODE_EXT={'.rs','.py','.m','.c','.cc','.cpp','.h','.hpp','.js','.ts','.sh','.sql','.tla','.wit'}
DOC_EXT={'.md','.rst','.tex'}
IGNORE={'.git','target','node_modules','.venv','venv','dist','build','__pycache__'}

def files(root):
    for p in pathlib.Path(root).rglob('*'):
        if p.is_file() and not any(x in IGNORE for x in p.parts): yield p

def nonblank_lines(p):
    try: return [x.rstrip() for x in p.read_text(errors='replace').splitlines() if x.strip()]
    except Exception: return []

def deps(root):
    n=0
    for p in pathlib.Path(root).rglob('Cargo.toml'):
        if any(x in IGNORE for x in p.parts): continue
        try:
            d=tomllib.loads(p.read_text())
            for k in ('dependencies','dev-dependencies','build-dependencies'): n+=len(d.get(k,{}) or {})
        except Exception: pass
    for name in ('requirements.txt','requirements-tools.txt'):
        for p in pathlib.Path(root).rglob(name):
            n+=sum(1 for x in p.read_text(errors='ignore').splitlines() if x.strip() and not x.lstrip().startswith('#'))
    return n

def snapshot(root):
    root=pathlib.Path(root).resolve(); code=[]; docs=[]; all_text=[]; big=[]; todos=0
    for p in files(root):
        ext=p.suffix.lower(); ls=nonblank_lines(p)
        if ext in CODE_EXT: code.extend(ls)
        elif ext in DOC_EXT: docs.extend(ls)
        else: continue
        all_text.extend(ls); todos+=sum(1 for x in ls if re.search(r'\b(TODO|FIXME|HACK)\b',x,re.I))
        if len(ls)>800: big.append({'path':str(p.relative_to(root)),'nonblank_lines':len(ls)})
    norm=[re.sub(r'\s+',' ',x.strip()) for x in code if len(x.strip())>=12]
    ctr=collections.Counter(norm); dup=sum(c-1 for c in ctr.values() if c>1); ratio=dup/max(1,len(norm))
    return {'root':str(root),'code_nonblank_lines':len(code),'doc_nonblank_lines':len(docs),'text_lines_total':len(all_text),'duplicate_line_ratio':round(ratio,6),'dependency_entries':deps(root),'todo_fixme_hack':todos,'large_files':big,'large_file_count':len(big),'files_scanned':sum(1 for _ in files(root))}

def main():
    a=argparse.ArgumentParser();a.add_argument('path',nargs='?',default='.');a.add_argument('--out');x=a.parse_args();s=snapshot(x.path);t=json.dumps(s,indent=2,ensure_ascii=False);print(t); pathlib.Path(x.out).write_text(t) if x.out else None
if __name__=='__main__':main()
