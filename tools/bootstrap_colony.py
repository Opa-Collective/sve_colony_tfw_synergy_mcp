#!/usr/bin/env python3
"""Self-feed the kernel and submit seed work packets."""
import argparse, os, pathlib, subprocess

def main():
    p=argparse.ArgumentParser();p.add_argument('--api',default=os.getenv('COLONY_API_URL','http://127.0.0.1:8080'));p.add_argument('--token',default=os.getenv('COLONY_API_TOKEN'));a=p.parse_args()
    if not a.token: raise SystemExit('COLONY_API_TOKEN required')
    here=pathlib.Path(__file__).resolve().parents[1]
    subprocess.check_call(['python3',str(here/'tools/self_feed.py'),'--api',a.api,'--token',a.token])
    packets=sorted((here/'seed/work_packets').glob('*.yaml'))
    subprocess.check_call(['python3',str(here/'tools/task_submit.py'),'--api',a.api,'--token',a.token,*map(str,packets)])
    print('bootstrap submitted:',len(packets),'work packets')
if __name__=='__main__':main()
