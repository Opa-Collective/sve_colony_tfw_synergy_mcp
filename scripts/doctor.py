#!/usr/bin/env python3
from __future__ import annotations
import argparse, pathlib, shutil, subprocess, sys, tomllib, json
try: import yaml
except ImportError: yaml=None
ROOT=pathlib.Path(__file__).resolve().parents[1]

def ok(msg): print(f"[ OK ] {msg}")
def warn(msg): print(f"[WARN] {msg}")
def fail(msg, errors): print(f"[FAIL] {msg}"); errors.append(msg)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--soft',action='store_true'); ap.add_argument('--repo-only',action='store_true'); a=ap.parse_args(); errors=[]
    py=list((ROOT/'tools').glob('*.py'))+list((ROOT/'scripts').glob('*.py'))
    for p in py:
        cp=subprocess.run([sys.executable,'-m','py_compile',str(p)],capture_output=True,text=True)
        if cp.returncode: fail(f'python syntax: {p.relative_to(ROOT)}: {cp.stderr.strip()}',errors)
    if not errors: ok(f'Python syntax ({len(py)} files)')
    for p in ROOT.rglob('*.yaml'):
        if '.git' in p.parts: continue
        if yaml is None: warn('PyYAML unavailable; YAML validation skipped'); break
        try: yaml.safe_load(p.read_text())
        except Exception as e: fail(f'YAML: {p.relative_to(ROOT)}: {e}',errors)
    else: ok('YAML syntax')
    for p in ROOT.rglob('*.toml'):
        try: tomllib.loads(p.read_text())
        except Exception as e: fail(f'TOML: {p.relative_to(ROOT)}: {e}',errors)
    ok('TOML syntax')
    for p in [ROOT/'colony.sh',*list((ROOT/'scripts').glob('*.sh'))]:
        if shutil.which('bash'):
            cp=subprocess.run(['bash','-n',str(p)],capture_output=True,text=True)
            if cp.returncode: fail(f'shell syntax: {p.relative_to(ROOT)}: {cp.stderr.strip()}',errors)
    ok('shell syntax')
    if a.repo_only:
        print(json.dumps({'ok':not errors,'errors':errors},indent=2)); raise SystemExit(0 if not errors else 1)
    for cmd,required in [('docker',True),('git',True),('curl',True),('rsync',False),('ansible-playbook',False),('cargo',False),('pdftotext',False)]:
        if shutil.which(cmd): ok(f'command {cmd}')
        elif required: fail(f'missing command: {cmd}',errors)
        else: warn(f'optional command missing: {cmd}')
    env=ROOT/'.env'
    if not env.exists(): warn('.env missing; run ./colony.sh init')
    else:
        txt=env.read_text(errors='ignore')
        for bad in ['change-me-long-random-token','REPLACE_VIA_VAULT_OR_SOPS']:
            if bad in txt: warn(f'.env still contains placeholder: {bad}')
    for f in ['models','gates','consortium','food_pipeline','autonomy','maintenance','projects']:
        p=ROOT/'config'/f'{f}.yaml'
        if p.exists(): ok(f'config/{f}.yaml')
        else: warn(f'config/{f}.yaml missing; init will seed it')
    if shutil.which('docker'):
        cp=subprocess.run(['docker','compose','config','--quiet'],cwd=ROOT,capture_output=True,text=True)
        if cp.returncode: warn('docker compose config did not validate (often because editable configs/.env are incomplete): '+cp.stderr.strip()[:500])
        else: ok('docker compose config')
    print(json.dumps({'ok':not errors,'errors':errors},indent=2))
    if errors and not a.soft: raise SystemExit(1)
if __name__=='__main__': main()
