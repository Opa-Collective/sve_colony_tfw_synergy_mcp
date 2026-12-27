#!/usr/bin/env python3
"""Controlled local demonstration; never production/model/provider evidence."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_trace import RuntimeTests
from sve_runtime.trace_cli import run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="demo-output")
    args = parser.parse_args()
    demo = RuntimeTests(methodName="test_complete_http_lifecycle_and_portable_export")
    demo.setUp()
    try:
        # Declare gates appropriate to this controlled demonstration. No pretend
        # mathematical, independent-scientific-reproduction or live-VPS PASS.
        demo.c["colony"]["required_gates"] = ["fixture_http_result", "trace_subject_bound"]
        t = demo.run_candidate()
        assert t["lifecycle"] == "RF" and t["result"]["tfw"]["trace_id"] == t["id"]
        assert demo.core.tasks[t["task_id"]]["status"] == "needs_human"
        t = demo.add_evidence(t)
        t = demo.action(t, "review", actor="simulated-separate-reviewer", candidate_digest=t["candidate_digest"],
                        verdict="approve", rationale="Controlled fixture: inspected identity and retained check output; not real model/production evidence", evidence_refs=t["evidence"][0]["evidence_refs"])
        t = demo.action(t, "accept", rationale="Controlled policy demonstration only; no real-world promotion")
        assert t["lifecycle"] == "DONE" and demo.core.tasks[t["task_id"]]["status"] == "completed"
        assert all("127.0.0.1" in url for url in (demo.core.url, demo.url))
        client = dict(demo.c)
        client["gateway"] = {**demo.c["gateway"], "host_url": demo.url.removesuffix("/v1/tfw")}
        result = run(client, ["export", t["id"], args.output])
        report = {"mode": "controlled-local-fixtures", "sqlite_and_http": "real", "model_colony_human_backends": "simulated",
                  "paid_api_calls": 0, "live_contabo_or_docker_test": False,
                  "trace_id": t["id"], "task_id": t["task_id"], "lifecycle": t["lifecycle"], "export": result["export"]}
        Path(result["export"]).joinpath("DEMO_SCOPE.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    finally:
        demo.tearDown()


if __name__ == "__main__": main()
