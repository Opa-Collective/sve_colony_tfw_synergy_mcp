#!/usr/bin/env python3
"""Offline/local P0 acceptance demo; real Wasm/crypto/escrow, fixture task API."""
import argparse
import io
import json
import sys
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from pypdf import PdfWriter
from test_sle import PipelineTests
from sve_runtime.material_cli import sle
from sve_runtime.trace_cli import run
from scripts.replay_capsule import replay


def main():
    p=argparse.ArgumentParser(); p.add_argument('--output',default='demo-v11-output'); a=p.parse_args()
    dest=Path(a.output).resolve()
    if dest.exists(): p.error('Output directory must be new')
    demo=PipelineTests(methodName='test_full_hybrid_food_wasm_signed_promotion_and_effect_pipeline'); demo.setUp()
    try:
        m=demo.app.materials
        chat=m.ingest('dialogue.txt','dialogue',b'User: create a bounded hybrid candidate.\nAssistant: sources remain data.','private')
        pdf=io.BytesIO(); w=PdfWriter(); w.add_blank_page(72,72); w.write(pdf)
        doc=m.ingest('paper.pdf','pdf',pdf.getvalue(),'private')
        package=io.BytesIO()
        with zipfile.ZipFile(package,'w') as z: z.writestr('src/input.py','VALUE = 1\n')
        sw=m.ingest('software.zip','software',package.getvalue(),'private')
        h=m.hybrid('mixed-input',[chat['sha256'],doc['sha256'],sw['sha256']])
        t=demo.candidate(food_refs=[h['sha256']])
        assert not demo.receiver.requests and not demo.app.cell.effects()
        t=demo.accept(t)
        assert not demo.receiver.requests
        e=demo.app.cell.effects()[0]
        demo.app.cell.dispatch(e['id'],'demo-human-operator')
        assert len(demo.receiver.requests)==1 and demo.app.cell.audit()['passed']
        cfg=dict(demo.cfg); cfg['gateway']={**cfg['gateway'],'host_url':demo.demo.url.removesuffix('/v1/tfw')}
        dest.mkdir(mode=0o700)
        trace=run(cfg,['export',t['id'],str(dest/'trace')])
        body=sle(cfg,['export-body','demo',str(dest/'body')])
        assert replay(Path(trace['export'])/'sle/replay-capsule.json')['passed']
        report={'release':'SVE × TFW Synergy v1.1.0','scope':'controlled-local-P0',
                'real':['PDF/ZIP parsing','Wasmtime execution','SQLite authority/CAS','Ed25519 signature','loopback HTTP effect and receipt','offline replay'],
                'simulated':['Colony/PostgreSQL task API','human/reviewer attribution'],
                'model_calls':0,'paid_api_calls':0,'external_network_effects':0,
                'live_contabo_or_docker_test':False,'trace_id':t['id'],'lifecycle':t['lifecycle'],
                'certificate_id':t['sle_commit']['certificate_id'],'body_export':body['export'],
                'trace_export':trace['export'],'loopback_receiver_calls':len(demo.receiver.requests)}
        (dest/'DEMO_REPORT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    finally: demo.tearDown()


if __name__=='__main__': main()
