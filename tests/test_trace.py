"""Behavior tests for v1 authority, continuity, artifact identity and recovery.

SQLite and HTTP are real; Colony/Paperclip/model backends are local fixtures.
These tests do not claim real Docker, PostgreSQL or provider integration.
"""
import copy
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from sve_runtime.config import ConfigError, load
from sve_runtime.http import RemoteError, request
from sve_runtime.server import Application, handler
from sve_runtime.trace import TraceStore
from test_runtime import Fixture, keys

ROOT = Path(__file__).resolve().parent.parent


def spec():
    return {"owner": "human-operator", "value": "Another worker can verify and continue a bounded result",
            "constraints": ["Canonical repository read-only"], "acceptance_criteria": ["Sourced proposal with uncertainty"],
            "verification_plan": ["Run relevant checks and retain their actual outputs"],
            "stop_conditions": ["Budget or scope exceeded"]}


def packet():
    return {"kind": "trace-contract", "role": "architect", "objective": "Inspect a bounded candidate",
            "priority": 10, "complexity": "normal", "risk": "medium", "max_cost_usd": 1,
            "payload": {"data_class": "private", "allow_task_spawn": False}}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = load(ROOT / "config/colony.example.yaml")
        self.store = TraceStore(self.tmp.name, self.c)
        self.t = self.store.create(spec(), packet())

    def tearDown(self):
        self.tmp.cleanup()

    def approved(self):
        self.t = self.store.approve(self.t["id"], self.t["revision"], "human-operator")
        return self.t

    def returned(self):
        self.approved()
        self.store.start(self.t["packet"], "executor-one")
        self.t = self.store.finish(self.t["packet"], {"proposal": "candidate", "result_artifact_sha256": "a" * 64})
        return self.t

    def evidence(self, *, kind="gate", gates=None):
        body = {"candidate_digest": self.t["candidate_digest"], "plan_digest": self.t["plan_digest"],
                "evidence_refs": ["b" * 64], "kind": kind, "environment": "controlled test fixture",
                "gates": gates or {k: True for k in self.c["colony"]["required_gates"]}, "rationale": "Actual fixture outputs retained"}
        self.t = self.store.evidence(self.t["id"], self.t["revision"], "human-operator", body)
        return body

    def review(self, verdict="approve"):
        self.t = self.store.review(self.t["id"], self.t["revision"], "separate-reviewer",
                                   {"candidate_digest": self.t["candidate_digest"], "verdict": verdict,
                                    "rationale": "Inspected the candidate and evidence", "evidence_refs": ["b" * 64]})

    def test_default_requires_a_human_approved_trace(self):
        self.assertTrue(self.c["tfw"]["require_approved_plan"])
        with self.assertRaises(ConfigError):
            self.store.start(self.t["packet"], "executor-one")

    def test_wrong_owner_and_stale_revision_refused(self):
        with self.assertRaises(ConfigError):
            self.store.approve(self.t["id"], 0, "other")
        self.approved()
        with self.assertRaises(ConfigError):
            self.store.approve(self.t["id"], 0, "human-operator")

    def test_scope_drift_prevents_execution(self):
        self.approved()
        bad = copy.deepcopy(self.t["packet"])
        bad["payload"]["data_class"] = "external"
        with self.assertRaises(ConfigError):
            self.store.start(bad, "executor-one")
        self.assertEqual(self.store.get(self.t["id"])["lifecycle"], "TS_DRAFT")

    def test_budget_digest_survives_postgres_float_roundtrip(self):
        exact = packet()
        exact["max_cost_usd"] = 5 / 22
        trace = self.store.create(spec(), exact)
        trace = self.store.approve(trace["id"], trace["revision"], "human-operator")
        roundtripped = copy.deepcopy(trace["packet"])
        roundtripped["max_cost_usd"] = 0.2272727272727273
        self.store.start(roundtripped, "executor-one")

        changed = packet()
        changed["max_cost_usd"] = 5 / 22
        trace = self.store.create(spec(), changed)
        trace = self.store.approve(trace["id"], trace["revision"], "human-operator")
        changed = copy.deepcopy(trace["packet"])
        changed["max_cost_usd"] += 1e-6
        with self.assertRaises(ConfigError):
            self.store.start(changed, "executor-one")

    def test_config_or_policy_drift_cannot_lower_approved_guards(self):
        self.approved()
        self.c["colony"]["required_gates"] = ["only_a_weak_check"]
        with self.assertRaises(ConfigError): self.store.start(self.t["packet"], "executor-one")
        self.assertEqual(self.store.get(self.t["id"])["lifecycle"], "TS_DRAFT")

    def test_plan_and_journal_are_append_only(self):
        self.approved()
        with self.store.db() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE plans SET body='{}'")
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("DELETE FROM events")
        with self.assertRaises(ConfigError):
            self.store.amend(self.t["id"], self.t["revision"], "human-operator", spec())

    def test_parallel_start_has_one_winner(self):
        self.approved()
        def start(_):
            try:
                self.store.start(self.t["packet"], "executor-one")
                return True
            except ConfigError:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(start, range(4))), 1)

    def test_restart_preserves_state_and_disallows_replay(self):
        self.approved()
        self.store.start(self.t["packet"], "executor-one")
        new = TraceStore(self.tmp.name, self.c)
        self.assertEqual(new.get(self.t["id"])["lifecycle"], "ONB")
        with self.assertRaises(ConfigError):
            new.start(self.t["packet"], "executor-two")

    def test_missing_gates_block_acceptance(self):
        self.returned(); self.evidence(gates={"unit_tests": True}); self.review()
        with self.assertRaises(ConfigError):
            self.store.accept(self.t["id"], self.t["revision"], "human-operator", "accept", lambda *a: {})

    def test_wrong_candidate_evidence_and_self_review_refused(self):
        self.returned()
        body = {"candidate_digest": "wrong", "plan_digest": self.t["plan_digest"]}
        with self.assertRaises(ConfigError):
            self.store.evidence(self.t["id"], self.t["revision"], "human-operator", body)
        self.evidence()
        with self.assertRaises(ConfigError):
            self.store.review(self.t["id"], self.t["revision"], "executor-one", {"candidate_digest": self.t["candidate_digest"]})

    def test_fresh_evidence_invalidates_earlier_review(self):
        self.returned(); self.evidence(); self.review(); self.evidence()
        self.assertEqual(self.t["reviews"], [])
        with self.assertRaises(ConfigError):
            self.store.accept(self.t["id"], self.t["revision"], "human-operator", "accept", lambda *a: {})

    def test_failed_gate_and_negative_review_block_acceptance(self):
        self.returned()
        gates = {k: True for k in self.c["colony"]["required_gates"]}; gates["unit_tests"] = False
        self.evidence(gates=gates); self.review()
        with self.assertRaises(ConfigError):
            self.store.accept(self.t["id"], self.t["revision"], "human-operator", "accept", lambda *a: {})
        self.evidence(); self.review("revise")
        with self.assertRaises(ConfigError):
            self.store.accept(self.t["id"], self.t["revision"], "human-operator", "accept", lambda *a: {})

    def test_real_environment_requirement_is_distinct_from_gate(self):
        self.c["tfw"]["require_environment_evidence"] = True
        self.returned(); self.evidence(); self.review()
        with self.assertRaises(ConfigError):
            self.store.accept(self.t["id"], self.t["revision"], "human-operator", "accept", lambda *a: {})

    def test_export_contains_goal_frozen_plan_result_and_hash_chain(self):
        self.returned(); self.evidence(); self.review()
        self.t = self.store.accept(self.t["id"], self.t["revision"], "human-operator", "Purpose and evidence checked", lambda *a: {"status": "completed"})
        export = self.store.export(self.t["id"])
        self.assertEqual(self.t["lifecycle"], "DONE")
        self.assertIn("candidate only", self.t["knowledge_disposition"])
        self.assertTrue(any(name.startswith("REVIEW__") for name in export["files"]))
        for name, data in export["files"].items():
            self.assertEqual(hashlib.sha256(data.encode()).hexdigest(), export["sha256"][name])

    def test_tampered_snapshot_cannot_export(self):
        with self.store.db() as c:
            c.execute("UPDATE traces SET snapshot=? WHERE id=?", (json.dumps({**self.t, "title": "altered"}), self.t["id"]))
            c.commit()
        with self.assertRaises(ConfigError):
            self.store.export(self.t["id"])

    def test_invalid_or_unstored_packet_fields_refused(self):
        for field, value in (("payload", []), ("max_cost_usd", float("inf")), ("complexity", "bogus"), ("allowed_tools", ["actuator"])):
            bad = {**packet(), field: value}
            with self.assertRaises(ConfigError): self.store.create(spec(), bad)
        for role in ("architect@contabo-1", "anthill@../x", "ghost@contabo-1"):
            self.c["roles"]["anthill"] = {"runtime": "wasm", "models": [], "max_cost_usd": 1}
            with self.assertRaises(ConfigError): self.store.create(spec(), {**packet(), "role": role})

    def test_rejected_trace_retains_its_plan(self):
        self.t = self.store.reject(self.t["id"], self.t["revision"], "human-operator", "Not useful")
        self.assertEqual(self.t["lifecycle"], "REJECTED")
        self.assertEqual(self.store.export(self.t["id"])["files"]["trace.json"].count("Not useful"), 1)


class CoreFixture:
    def __init__(self, human, worker):
        self.tasks, self.artifacts, self.calls = {}, {}, []
        fixture = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def reply(self, code, data, raw=False):
                data = data if raw else json.dumps(data).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            def do_GET(self):
                if self.path.startswith("/v1/artifacts/"):
                    sha = self.path.rsplit("/", 1)[-1]
                    return self.reply(200, fixture.artifacts[sha], True) if sha in fixture.artifacts else self.reply(404, {})
                if self.path.startswith("/v1/tasks/"):
                    id_ = self.path.rsplit("/", 1)[-1]
                    return self.reply(200, fixture.tasks[id_]) if id_ in fixture.tasks else self.reply(404, {})
                self.reply(404, {})
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                auth = self.headers.get("Authorization", "").removeprefix("Bearer ")
                if self.path == "/v1/artifacts":
                    sha = hashlib.sha256(raw).hexdigest(); fixture.artifacts[sha] = raw
                    return self.reply(201, {"sha256": sha})
                body = json.loads(raw); fixture.calls.append((self.path, body))
                if self.path == "/v1/tasks":
                    id_ = body["id"]
                    fixture.tasks.setdefault(id_, {**body, "status": "pending", "result": {}})
                    return self.reply(201, {"id": id_})
                if self.path.endswith("/lease"):
                    id_ = self.path.split("/")[3]; fixture.tasks[id_]["status"] = "leased"
                    return self.reply(200, {k: fixture.tasks[id_].get(k) for k in ("id", "kind", "role", "objective", "priority", "complexity", "risk", "payload", "max_cost_usd")})  # colony-api lease projection
                if self.path.endswith("/complete"):
                    id_ = self.path.split("/")[3]; fixture.tasks[id_].update(status="needs_human" if body["outcome"] == "needs_human" else "quarantined", result=body["result"])
                    return self.reply(200, {"ok": True})
                if self.path.endswith("/renew"): return self.reply(200, {"ok": True})
                if self.path.endswith("/evidence"):
                    if auth != human: return self.reply(403, {})
                    id_ = self.path.split("/")[3]; fixture.tasks[id_]["result"]["hard_gates"] = body["gates"]
                    return self.reply(200, {"ok": True})
                if self.path.endswith("/resolve"):
                    if auth != human: return self.reply(403, {})
                    id_ = self.path.split("/")[3]
                    task = fixture.tasks[id_]
                    if body["decision"] == "approve" and (task["status"] != "needs_human" or not task["result"].get("hard_gates")):
                        return self.reply(409, {})
                    task["status"] = {"approve": "completed", "reject": "cancelled", "quarantine": "quarantined"}[body["decision"]]
                    return self.reply(200, {"ok": True, "task_id": id_, "status": task["status"]})
                if self.path == "/v1/chat/completions":
                    return self.reply(200, {"model": body["model"], "choices": [{"message": {"content": "A sourced candidate; actual production evidence remains unverified"}}], "usage": {"prompt_tokens": 4, "completion_tokens": 5}})
                self.reply(404, {})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.c = load(ROOT / "config/colony.example.yaml")
        env = keys(self.c); self.human = env["COLONY_HUMAN_TOKEN"]
        env["TFW_HUMAN_TOKEN_SHA256"] = hashlib.sha256(self.human.encode()).hexdigest()
        self.env = patch.dict(os.environ, env); self.env.start()
        self.core = CoreFixture(self.human, env["COLONY_API_TOKEN"])
        self.c["colony"]["internal_url"] = self.core.url; self.c["gateway"]["upstream_url"] = self.core.url
        self.app = Application(self.c, self.tmp.name, Path(self.tmp.name) / "state")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/tfw"

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.core.close(); self.env.stop(); self.tmp.cleanup()

    def test_anthill_result_is_recorded_with_the_same_checks(self):
        self.c["roles"]["anthill"] = {"runtime": "wasm", "models": [], "max_cost_usd": 1}
        fleet = {**packet(), "role": "anthill@contabo-1", "payload": {"data_class": "external", "allow_task_spawn": False,
                 "wasm": {"module_sha256": "a" * 64, "input": {}}, "wasm_policy": self.c["wasm"]}}
        t = request(self.url + "/create", self.human, {"plan": spec(), "packet": fleet}, method="POST")
        t = self.action(t, "approve-plan")
        self.app.reconcile_anthill()
        self.assertEqual(self.app.traces.get(t["id"])["lifecycle"], "TS_DRAFT")  # not finished remotely yet
        self.core.tasks[t["task_id"]].update(status="needs_human", result={"result_artifact_sha256": "c" * 64, "house": "contabo-1"})
        self.app.reconcile_anthill()
        done = self.app.traces.get(t["id"])
        self.assertEqual((done["lifecycle"], done["executor"], done["candidate_digest"]), ("RF", "contabo-1", "c" * 64))

    def test_worker_lanes_lease_concurrently(self):
        from sve_runtime.worker import Worker
        self.c["gateway"]["max_concurrency"] = 6
        seen, barrier = set(), threading.Barrier(3, timeout=5)
        def lease(worker, task_id=None):
            seen.add(worker.worker_id); barrier.wait(); self.app.stop.set()
        with patch.object(Worker, "lease", lease):
            threads = self.app.start_worker()
            for thread in threads:
                thread.join(5)
        self.assertEqual((len(threads), len(seen)), (3, 3))

    def create(self):
        return request(self.url + "/create", self.human, {"plan": spec(), "packet": packet()}, method="POST")

    def action(self, t, name, **body):
        return request(self.url + "/" + t["id"] + "/" + name, self.human,
                       {"actor": "human-operator", "expected_revision": t["revision"], **body}, method="POST")

    def run_candidate(self):
        t = self.action(self.create(), "approve-plan")
        task = self.app.worker.lease(t["task_id"])
        outcome, result = self.app.worker.run_task(task)
        self.assertEqual(outcome, "needs_human")
        return request(self.url + "/" + t["id"], self.human)

    def add_evidence(self, t, **extra):
        raw = b"controlled integration check result; not a real provider/VPS test"
        ref = request(self.core.url + "/v1/artifacts", self.human, raw, method="POST")["sha256"]
        return self.action(t, "evidence", candidate_digest=t["candidate_digest"], plan_digest=t["plan_digest"],
                           evidence_refs=[ref], kind="gate", environment="local HTTP fixture", rationale="Checked bounded task behavior",
                           gates={k: True for k in self.c["colony"]["required_gates"]}, **extra)

    def test_worker_and_paperclip_keys_cannot_approve(self):
        for token in (os.environ["COLONY_API_TOKEN"], os.environ["GATEWAY_CLIENT_TOKEN"], os.environ["COLONY_INTEGRATION_TOKEN"]):
            with self.assertRaises(RemoteError) as e:
                request(self.url + "/create", token, {"plan": spec(), "packet": packet()}, method="POST")
            self.assertEqual(e.exception.status, 403)
        self.assertFalse(self.core.tasks)

    def test_draft_creation_neither_submits_nor_calls_a_model(self):
        self.create()
        self.assertFalse(self.core.tasks)
        self.assertFalse(self.core.calls)

    def test_complete_http_lifecycle_and_portable_export(self):
        t = self.run_candidate(); self.assertEqual(t["lifecycle"], "RF")
        t = self.add_evidence(t)
        t = self.action(t, "review", actor="separate-human-reviewer", candidate_digest=t["candidate_digest"],
                        verdict="approve", rationale="Inspected artifact content and limits", evidence_refs=t["evidence"][0]["evidence_refs"])
        t = self.action(t, "accept", rationale="Accepted bounded proposal; no deployment implied")
        self.assertEqual(t["lifecycle"], "DONE")
        self.assertEqual(self.core.tasks[t["task_id"]]["status"], "completed")
        exported = request(self.url + "/" + t["id"] + "/export", self.human)
        self.assertIn(t["candidate_digest"], exported["files"]["trace.json"])
        self.assertEqual(self.action(t, "accept", rationale="retry")["revision"], t["revision"])

    def test_unknown_or_corrupted_artifact_is_refused(self):
        t = self.run_candidate()
        body = {"actor": "human-operator", "expected_revision": t["revision"], "evidence_refs": ["b" * 64]}
        with self.assertRaises(RemoteError) as e:
            request(self.url + "/" + t["id"] + "/evidence", self.human, body, method="POST")
        self.assertEqual(e.exception.status, 404)
        self.core.artifacts["b" * 64] = b"corrupt"
        with self.assertRaises(RemoteError):
            request(self.url + "/" + t["id"] + "/evidence", self.human, body, method="POST")
        self.assertEqual(self.app.traces.get(t["id"])["revision"], t["revision"])

    def test_scope_tampering_before_model_has_zero_model_calls(self):
        t = self.action(self.create(), "approve-plan")
        self.core.tasks[t["task_id"]]["payload"]["data_class"] = "external"
        task = self.app.worker.lease(t["task_id"])
        outcome, result = self.app.worker.run_task(task)
        self.assertEqual(outcome, "quarantine")
        self.assertIn("differs", result["message"])
        self.assertFalse(any(path == "/v1/chat/completions" for path, body in self.core.calls))

    def test_acceptance_without_review_never_reaches_colony_decision(self):
        t = self.add_evidence(self.run_candidate())
        with self.assertRaises(RemoteError): self.action(t, "accept", rationale="skip review")
        self.assertFalse(any(path.endswith("/resolve") for path, body in self.core.calls))

    def test_reconcile_result_after_interrupted_local_record(self):
        t = self.action(self.create(), "approve-plan")
        task = self.app.worker.lease(t["task_id"])
        with patch.object(self.app.traces, "finish", side_effect=OSError("interrupted record")):
            with self.assertRaises(OSError): self.app.worker.run_task(task)
        t = self.app.traces.get(t["id"])
        self.assertEqual(t["lifecycle"], "ONB")
        t = self.action(t, "recover")
        self.assertEqual(t["lifecycle"], "RF")
        self.assertEqual(sum(path == "/v1/chat/completions" for path, body in self.core.calls), 1)

    def test_reject_pending_task_cancels_before_execution(self):
        t = self.action(self.create(), "approve-plan")
        t = self.action(t, "reject", rationale="Purpose no longer applies")
        self.assertEqual(t["lifecycle"], "REJECTED")
        self.assertEqual(self.core.tasks[t["task_id"]]["status"], "cancelled")

    def test_quarantine_records_both_layers_and_blocks_acceptance(self):
        t = self.run_candidate()
        t = self.action(t, "quarantine", rationale="A material claim needs correction")
        self.assertEqual(t["lifecycle"], "BLOCKED")
        self.assertEqual(self.core.tasks[t["task_id"]]["status"], "quarantined")
        with self.assertRaises(RemoteError): self.action(t, "accept", rationale="skip correction")

    def test_cli_refuses_to_guess_what_old_evidence_applies_to(self):
        from sve_runtime.trace_cli import run
        t = self.run_candidate(); client = copy.deepcopy(self.c)
        client["gateway"]["host_url"] = self.url.removesuffix("/v1/tfw")
        p = Path(self.tmp.name) / "wrong.yaml"
        p.write_text("candidate_digest: wrong\nplan_digest: wrong\nfiles: []\n")
        with self.assertRaises(ConfigError): run(client, ["evidence", t["id"], str(p)])


class PaperclipTraceTests(unittest.TestCase):
    def test_draft_blocks_model_and_requires_owner_approval(self):
        with tempfile.TemporaryDirectory() as d:
            c = load(ROOT / "config/colony.example.yaml"); f = Fixture()
            try:
                with patch.dict(os.environ, keys(c)):
                    c["colony"]["internal_url"] = f.url; c["paperclip"].update(internal_url=f.url)
                    c["gateway"]["upstream_url"] = f.url
                    app = Application(c, d, Path(d) / "state")
                    registry = Path(d) / "runtime/paperclip/agents.json"; registry.parent.mkdir(parents=True)
                    registry.write_text(json.dumps({"company_id": f.company, "agents": {f.agent: {"role": "architect", "api_key": "fixture"}}}))
                    job = {"payload": {"runId": str(uuid.uuid4()), "agentId": f.agent, "sveRole": "architect", "context": {"issueId": f.issue}}}
                    out = app.bridge.run(job)
                    self.assertEqual(out["status"], "blocked"); self.assertEqual(f.completions, 0)
                    t = app.traces.get(out["trace_id"])
                    self.assertFalse(t["plan_approved"])
                    self.assertEqual(f.patches[-1][1]["status"], "in_review")
                    card = next(iter(f.interactions.values()))
                    self.assertEqual((card["resolverPolicy"], card["continuationPolicy"]), ("human_only", "wake_assignee"))
                    self.assertIn(t["id"], card["payload"]["prompt"])
                    self.assertFalse(any((body.get("unblockDescriptor") or {}).get("owner") == "board" for _, body, _ in f.patches))
                    out2 = app.bridge.run({"payload": {**job["payload"], "runId": str(uuid.uuid4())}})
                    self.assertEqual(out2["trace_id"], out["trace_id"])
                    self.assertEqual(out2["interaction_id"], out["interaction_id"])
                    self.assertEqual(len(f.interactions), 1)
                    self.assertEqual(len(app.traces.list()), 1)
                    app.trace_service.action(t["id"], "approve-plan", {"actor": t["owner"], "expected_revision": t["revision"]}, os.environ["COLONY_HUMAN_TOKEN"])
                    out3 = app.bridge.run({"payload": {**job["payload"], "runId": str(uuid.uuid4())}})
                    self.assertEqual(out3["status"], "needs_human")
                    self.assertEqual(out3["trace_id"], out["trace_id"])
                    self.assertEqual(f.completions, 1)
                    self.assertEqual(app.traces.get(t["id"])["lifecycle"], "RF")
            finally:
                f.close()


if __name__ == "__main__": unittest.main()
