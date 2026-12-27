#!/usr/bin/env python3
import argparse, subprocess, os, pathlib
p=argparse.ArgumentParser();p.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080'));p.add_argument('--token',default=os.getenv('COLONY_API_TOKEN'));a=p.parse_args()
if not a.token: raise SystemExit('COLONY_API_TOKEN required')
subprocess.check_call(['python3',str(pathlib.Path(__file__).with_name('food_ingest.py')),'--api',a.api,'--token',a.token,'--path',str(pathlib.Path(__file__).resolve().parents[1]),'--tag','kernel','--exclude','.git,target,data,manual_outbox,manual_inbox'])
