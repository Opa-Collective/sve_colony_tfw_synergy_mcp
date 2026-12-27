#!/usr/bin/env python3
"""Bridge tasks to paid interactive LLM UIs without pretending they are APIs."""
import argparse, json, pathlib, datetime

def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest='cmd',required=True)
    e=sub.add_parser('export');e.add_argument('packet');e.add_argument('--out',default='manual_outbox')
    i=sub.add_parser('import');i.add_argument('response');i.add_argument('--task-id',required=True);i.add_argument('--out',default='manual_inbox')
    a=ap.parse_args()
    if a.cmd=='export':
        p=pathlib.Path(a.packet); data=p.read_text(); out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=True); target=out/(p.stem+'_PROMPT.md');target.write_text('# Manual external review packet\n\n'+data+'\n\nReturn: conclusion, evidence, uncertainty, counterexamples, unresolved questions.\n');print(target)
    else:
        src=pathlib.Path(a.response);out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=True);meta={'task_id':a.task_id,'imported_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':'manual_external_llm'};(out/(a.task_id+'.json')).write_text(json.dumps(meta,indent=2));(out/(a.task_id+'.md')).write_bytes(src.read_bytes());print(out)
if __name__=='__main__':main()
