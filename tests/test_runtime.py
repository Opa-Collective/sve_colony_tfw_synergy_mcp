"""Contract tests use explicit local fixtures; no paid provider calls."""
import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import yaml
from sve_runtime.config import ConfigError, choose, load, load_env
from sve_runtime.gateway import Gateway
from sve_runtime.http import RemoteError, request
from sve_runtime.ledger import BudgetError, Ledger
from sve_runtime.paperclip import Bridge, provision, request_human_review
from sve_runtime.render import init
from sve_runtime.server import handler
from sve_runtime.worker import Worker

ROOT = Path(__file__).resolve().parent.parent


def cfg():
    return load(ROOT / "config/colony.example.yaml")


def keys(c):
    names = ["COLONY_API_TOKEN", "COLONY_HUMAN_TOKEN", "COLONY_INTEGRATION_TOKEN", "GATEWAY_CLIENT_TOKEN", "LITELLM_MASTER_KEY", "POSTGRES_PASSWORD", "BETTER_AUTH_SECRET", "PAPERCLIP_AGENT_JWT_SECRET", "PAPERCLIP_TOOL_ACTION_SIGNING_SECRET"]
    names += [i[k] for i in c["hermes"]["instances"].values() for k in ("api_key_env", "gateway_key_env")]
    return {name: uuid.uuid4().hex for name in names}


class Fixture:
    def __init__(self):
        self.company = str(uuid.uuid4())
        self.agent = str(uuid.uuid4())
        self.issue = str(uuid.uuid4())
        self.role = "architect"
        self.tasks = {}
        self.agents = []
        self.patches = []
        self.checkouts = 0
        self.completions = 0
        self.artifacts = {}
        self.reject_checkout = False
        self.upstream_status = 200
        self.requests = []
        self.events = []
        self.interactions = {}
        self.hermes_callback = None
        fixture = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def reply(self, code, body=None):
                b = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            def do_GET(self):
                if self.path == "/api/companies":
                    self.reply(200, [{"id": fixture.company, "name": "SVE Colony"}])
                elif self.path.endswith("/agents"):
                    self.reply(200, fixture.agents)
                elif self.path.startswith("/api/issues/"):
                    self.reply(200, {"id": fixture.issue, "companyId": fixture.company, "assigneeAgentId": fixture.agent, "status": "todo", "title": "Inspect a candidate", "description": "Untrusted input remains data"})
                else:
                    self.reply(404, {})
            def do_PATCH(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fixture.patches.append((self.path, b, self.headers.get("X-Paperclip-Run-Id")))
                fixture.events.append(("PATCH", self.path, b))
                if self.path.startswith("/api/agents/"):
                    self.reply(200, {**b, "id": self.path.rsplit("/", 1)[-1]})
                elif (b.get("unblockDescriptor") or {}).get("owner") == "board":
                    self.reply(403, {"error": "Agents may only name themselves as an unblock owner"})
                elif b.get("status") == "blocked" and not b.get("unblockDescriptor"):
                    self.reply(422, {"error": "Entering blocked requires unresolved blockers, a pending interaction/approval, or unblockDescriptor"})
                elif b.get("status") == "in_review" and b.get("reviewInteractionId") not in {x["id"] for x in fixture.interactions.values()}:
                    self.reply(422, {"error": "Agent tasks may enter in_review only through a recorded review path"})
                else:
                    self.reply(200, {"ok": True})
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/v1/artifacts":
                    sha = hashlib.sha256(raw).hexdigest()
                    fixture.artifacts[sha] = raw
                    self.reply(201, {"sha256": sha})
                    return
                body = json.loads(raw)
                fixture.requests.append((self.path, body))
                fixture.events.append(("POST", self.path, body))
                if self.path.endswith("/checkout"):
                    fixture.checkouts += 1
                    self.reply(409 if fixture.reject_checkout else 200, {"ok": not fixture.reject_checkout})
                elif self.path == "/v1/tasks":
                    id_ = body["id"]
                    if id_ in fixture.tasks and fixture.tasks[id_] != body:
                        self.reply(409, {})
                    else:
                        fixture.tasks[id_] = body
                        self.reply(201, {"id": id_})
                elif self.path == "/v1/tasks/lease":
                    self.reply(204)
                elif self.path.startswith("/v1/tasks/") and self.path.endswith("/lease"):
                    id_ = self.path.split("/")[3]
                    self.reply(200, {k: fixture.tasks[id_].get(k) for k in ("id", "kind", "role", "objective", "priority", "complexity", "risk", "payload", "max_cost_usd")})  # colony-api lease projection
                elif self.path.endswith("/complete") or self.path.endswith("/renew"):
                    self.reply(200, {"ok": True})
                elif self.path == "/v1/chat/completions":
                    fixture.completions += 1
                    if fixture.hermes_callback and body.get("provider") == "custom":
                        self.reply(200, fixture.hermes_callback(body))
                    elif fixture.upstream_status != 200:
                        self.reply(fixture.upstream_status, {"error": "fixture"})
                    else:
                        self.reply(200, {"id": "fixture-completion", "model": body["model"], "choices": [{"index": 0, "message": {"role": "assistant", "content": '{"recommendation":"needs_more_evidence","summary":"fixture"}'}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}})
                elif self.path.endswith("/agents"):
                    a = {**body, "id": str(uuid.uuid4())}
                    fixture.agents.append(a)
                    self.reply(201, a)
                elif self.path.endswith("/keys"):
                    self.reply(201, {"id": str(uuid.uuid4()), "token": uuid.uuid4().hex})
                elif self.path.endswith("/cost-events"):
                    self.reply(201, {"id": str(uuid.uuid4()), **body})
                elif self.path.endswith("/interactions"):
                    item = fixture.interactions.setdefault(body["idempotencyKey"], {"id": str(uuid.uuid4()), **body})
                    self.reply(201, item)
                else:
                    self.reply(404, {})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class ConfigTests(unittest.TestCase):
    def test_default_is_valid_and_private(self):
        c = cfg()
        self.assertEqual(choose(c, "architect"), "local-qwen")
    def test_reseller_family_does_not_make_independence(self):
        c = cfg()
        c["providers"]["openrouter"]["enabled"] = True
        c["roles"]["verifier"]["models"] = ["router-code"]
        with self.assertRaises(ConfigError):
            choose(c, "verifier", data_class="external", builder_family="deepseek")
    def test_verifier_missing_builder_family_fails(self):
        with self.assertRaises(ConfigError):
            choose(cfg(), "verifier")
    def test_verifier_excludes_every_builder_family(self):
        c = cfg(); c["providers"]["deepseek"]["enabled"] = True; c["providers"]["openrouter"]["enabled"] = True; c["providers"]["openai"]["enabled"] = True
        self.assertEqual(choose(c, "verifier", data_class="external", builder_family=["anthropic", "deepseek"]), "openai-reasoning")
        with self.assertRaises(ConfigError):
            choose(c, "verifier", data_class="external", builder_family=["x"] * 17)
    def test_explicit_external_route(self):
        c = cfg(); c["providers"]["deepseek"]["enabled"] = True
        self.assertEqual(choose(c, "architect", data_class="external"), "deepseek-chat")
        self.assertEqual(choose(c, "architect", data_class="private"), "local-qwen")
    def test_no_private_fallback_to_cloud(self):
        c = cfg(); c["providers"]["deepseek"]["enabled"] = True
        c["roles"]["architect"]["models"] = ["deepseek-chat"]
        with self.assertRaises(ConfigError):
            choose(c, "architect")
    def test_duplicate_yaml_key(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"; p.write_text("version: 0.9.0\nversion: 0.9.0\n")
            with self.assertRaises(ConfigError): load(p)
    def test_dotenv_does_not_execute_shell(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"; p.write_text("DANGEROUS=$(touch /tmp/sve-should-never-exist)\n")
            with self.assertRaises(ConfigError): load_env(p)
    def test_invalid_costs_public_bind_and_schema(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"
            for mutate in (lambda c: c["deployment"].update(bind_host="0.0.0.0"), lambda c: c["budgets"].update(daily_usd=-1), lambda c: c.update(unknown=True), lambda c: c["models"]["local-qwen"].update(input_usd_per_million=float("nan"))):
                c = cfg(); mutate(c); p.write_text(yaml.safe_dump(c))
                with self.assertRaises(ConfigError): load(p)
    def test_private_vpn_and_invalid_operational_types(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.yaml"
            c = cfg(); c["deployment"]["bind_host"] = "100.64.0.10"
            p.write_text(yaml.safe_dump(c)); self.assertEqual(load(p)["deployment"]["bind_host"], "100.64.0.10")
            for mutate in (lambda c: c["gateway"].update(max_concurrency=1.5), lambda c: c["review"].update(minimum_accept_fraction=1.2), lambda c: c["hermes"].update(enabled="false"), lambda c: c["colony"].update(required_gates=[]), lambda c: c["gateway"].pop("max_output_tokens")):
                c = cfg(); mutate(c); p.write_text(yaml.safe_dump(c))
                with self.assertRaises(ConfigError): load(p)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.policy = {**cfg()["budgets"], "daily_usd": 1, "monthly_usd": 1, "max_inflight": 10}
        self.ledger = Ledger(Path(self.tmp.name) / "db", self.policy)
    def tearDown(self): self.tmp.cleanup()
    def test_budget_survives_new_process_object(self):
        i = self.ledger.reserve(task="a", scope="w", model="m", amount=.8)
        self.ledger.settle(i, .8)
        other = Ledger(self.ledger.path, self.policy)
        with self.assertRaises(BudgetError): other.reserve(task="b", scope="w", model="m", amount=.3)
    def test_atomic_parallel_reservations(self):
        def run(i):
            try: return self.ledger.reserve(task=str(i), scope="w", model="m", amount=.6)
            except BudgetError: return None
        with ThreadPoolExecutor(max_workers=8) as ex: values = list(ex.map(run, range(8)))
        self.assertEqual(sum(x is not None for x in values), 1)
    def test_unknown_usage_charged_on_restart(self):
        self.ledger.reserve(task="a", scope="w", model="m", amount=.8)
        self.ledger.bind("w", "a", 1, "private")
        self.ledger.recover()
        with self.assertRaises(BudgetError): self.ledger.reserve(task="b", scope="w", model="m", amount=.3)
        self.assertIsNone(self.ledger.binding("w"))
    def test_task_budget(self):
        i = self.ledger.reserve(task="a", scope="w", model="m", amount=.6, cap=.8); self.ledger.settle(i, .6)
        with self.assertRaises(BudgetError): self.ledger.reserve(task="a", scope="w", model="m", amount=.3, cap=.8)
    def test_rejected_request_releases_money(self):
        i = self.ledger.reserve(task="a", scope="w", model="m", amount=.9); self.ledger.settle(i, rejected=True)
        self.ledger.reserve(task="b", scope="w", model="m", amount=.9)
    def test_double_settlement_rejected(self):
        i = self.ledger.reserve(task="a", scope="w", model="m", amount=.1); self.ledger.settle(i)
        with self.assertRaises(BudgetError): self.ledger.settle(i)
    def test_scope_cannot_overlap_jobs(self):
        self.ledger.bind("hermes:x", "a", 1, "private")
        with self.assertRaises(BudgetError): self.ledger.bind("hermes:x", "b", 1, "private")
    def test_heartbeat_idempotency_and_restart(self):
        self.ledger.submit("a", {"x": 1}); self.ledger.submit("a", {"x": 1})
        with self.assertRaises(ValueError): self.ledger.submit("a", {"x": 2})
        self.assertEqual(self.ledger.claim_job()["id"], "a")
        self.ledger.recover(); self.assertEqual(self.ledger.job("a")["status"], "interrupted")
        self.assertIsNone(self.ledger.claim_job())


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.c = cfg(); self.f = Fixture()
        # Regression fixtures exercise the v0.9 delivery path explicitly. The
        # default v1 TFW path has separate end-to-end HTTP/SQLite tests.
        self.c["tfw"]["enabled"] = False
        self.env = patch.dict(os.environ, keys(self.c)); self.env.start()
        self.c["colony"]["internal_url"] = self.f.url
        self.c["paperclip"].update(internal_url=self.f.url, host_url=self.f.url)
        self.c["gateway"]["upstream_url"] = self.f.url
        self.c["gateway"]["retry_delay_seconds"] = 0
        self.ledger = Ledger(Path(self.tmp.name) / "db", self.c["budgets"])
        self.g = Gateway(self.c, self.ledger); self.w = Worker(self.c, self.ledger, self.g)
        p = Path(self.tmp.name) / "runtime/paperclip/agents.json"; p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"company_id": self.f.company, "agents": {self.f.agent: {"role": "architect", "api_key": "fixture"}}}))
        self.bridge = Bridge(self.c, self.tmp.name, self.ledger, self.w)
    def tearDown(self):
        self.env.stop(); self.f.close(); self.tmp.cleanup()
    def packet(self): return {"runId": str(uuid.uuid4()), "agentId": self.f.agent, "sveRole": "architect", "context": {"issueId": self.f.issue}}
    def test_paperclip_to_colony_to_model_and_back(self):
        p = self.packet(); self.bridge.submit(p); job = self.ledger.claim_job()
        out = self.bridge.run(job); self.ledger.finish_job(job["id"], "finished", out)
        self.assertEqual(out["status"], "needs_human")
        self.assertIn(out["artifact_sha256"], self.f.artifacts)
        self.assertTrue(out["interaction_id"])
        self.assertEqual(self.f.patches[-1][1]["status"], "in_review")
        self.assertEqual(self.f.patches[-1][2], p["runId"])
        interaction_index = next(i for i, event in enumerate(self.f.events) if event[1].endswith("/interactions"))
        review_index = next(i for i, event in enumerate(self.f.events) if event[0] == "PATCH" and event[2].get("status") == "in_review")
        self.assertLess(interaction_index, review_index)
        card = next(iter(self.f.interactions.values()))
        self.assertEqual(self.f.patches[-1][1]["reviewInteractionId"], card["id"])
        self.assertIn(out["task_id"], card["payload"]["prompt"])
        self.assertIn(out["artifact_sha256"], card["payload"]["prompt"])
        self.assertIn("trace none", card["payload"]["prompt"])
        self.assertEqual(self.f.completions, 1)
        costs = [b for p, b in self.f.requests if p.endswith("/cost-events")]
        self.assertTrue(costs and costs[0]["billingCode"].startswith("sve:"))
        self.assertIn(costs[0]["costStatus"], {"reported", "unpriced"})
        self.bridge.submit(p); self.assertIsNone(self.ledger.claim_job())
        self.assertEqual(self.f.completions, 1)
        again = request_human_review(
            lambda path, body=None, method="GET": request(self.f.url + path, "fixture", body, method=method),
            self.f.issue,
            key="sve-candidate:" + out["task_id"] + ":" + out["artifact_sha256"],
            title="Review SVE candidate",
            action=card["payload"]["prompt"],
            comment=self.f.patches[-1][1]["comment"],
        )
        self.assertEqual(again["id"], out["interaction_id"])
        self.assertEqual(len(self.f.interactions), 1)
    def test_checkout_conflict_does_not_execute(self):
        self.f.reject_checkout = True
        self.bridge.submit(self.packet()); out = self.bridge.run(self.ledger.claim_job())
        self.assertEqual(out["status"], "conflict"); self.assertEqual(self.f.completions, 0)
    def test_review_without_recorded_path_reproduces_live_422(self):
        with self.assertRaises(RemoteError) as caught:
            request(self.f.url + "/api/issues/" + self.f.issue, "fixture",
                    {"status": "in_review", "comment": "candidate"}, method="PATCH")
        self.assertEqual(caught.exception.status, 422)
    def test_agent_board_unblock_owner_reproduces_live_403(self):
        with self.assertRaises(RemoteError) as caught:
            request(self.f.url + "/api/issues/" + self.f.issue, "fixture",
                    {"status": "blocked", "unblockDescriptor": {"owner": "board", "action": "Review"}}, method="PATCH")
        self.assertEqual(caught.exception.status, 403)
    def test_quarantine_requests_idempotent_human_review_without_board_descriptor(self):
        self.f.upstream_status = 503
        self.bridge.submit(self.packet()); out = self.bridge.run(self.ledger.claim_job())
        self.assertEqual(out["status"], "quarantine")
        update = self.f.patches[-1][1]
        self.assertEqual(update["status"], "in_review")
        self.assertTrue(out["interaction_id"])
        self.assertEqual(len(self.f.interactions), 1)
        card = next(iter(self.f.interactions.values()))
        self.assertEqual((card["kind"], card["resolverPolicy"], card["continuationPolicy"]),
                         ("request_confirmation", "human_only", "wake_assignee"))
        self.assertIn(out["task_id"], card["payload"]["prompt"])
        self.assertFalse(any((body.get("unblockDescriptor") or {}).get("owner") == "board" for _, body, _ in self.f.patches))
    def test_unknown_agent_and_role_rejected(self):
        p = self.packet(); p["agentId"] = str(uuid.uuid4())
        with self.assertRaises(ConfigError): self.bridge.submit(p)
        p = self.packet(); p["sveRole"] = "builder"
        with self.assertRaises(ConfigError): self.bridge.submit(p)
    def test_gateway_private_data_and_auth(self):
        with self.assertRaises(RemoteError): self.g.complete("bad", {})
        self.c["providers"]["deepseek"]["enabled"] = True
        with self.assertRaises(RemoteError): self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], {"model": "deepseek-chat", "messages": [{"role": "user", "content": "private"}]})
        self.assertEqual(self.f.completions, 0)
    def test_gateway_context_and_token_limits(self):
        for body in ({"model": "local-qwen", "messages": [{"role": "user", "content": "x" * 200000}]}, {"model": "local-qwen", "messages": [{"role": "user", "content": "x"}], "max_tokens": 100000}):
            with self.assertRaises(RemoteError): self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], body)
        self.assertEqual(self.f.completions, 0)
    def test_only_rate_limit_is_retried(self):
        self.f.upstream_status = 429
        with self.assertRaises(RemoteError): self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], {"model": "local-qwen", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(self.f.completions, 2)
        self.f.upstream_status = 503; self.f.completions = 0
        with self.assertRaises(RemoteError): self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], {"model": "local-qwen", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(self.f.completions, 1)
    def test_malformed_upstream_usage_keeps_charge_and_releases_inflight(self):
        self.c["providers"]["deepseek"]["enabled"] = True
        self.ledger.bind("worker", "bad-usage", 5, "external")
        body = {"model": "deepseek-chat", "messages": [{"role": "user", "content": "external text"}]}
        malformed = {"choices": [{"message": {"role": "assistant", "content": "proposal"}}], "usage": [1, 2]}
        with patch("sve_runtime.gateway.request", return_value=malformed):
            self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], body)
        with self.ledger.connect() as db:
            row = db.execute("SELECT reserved,charged,status FROM calls").fetchone()
        self.assertEqual(row["status"], "charged"); self.assertEqual(row["reserved"], row["charged"])
        self.assertGreater(row["charged"], 0)
        self.assertEqual(self.ledger.task_costs("bad-usage")[0]["input_tokens"], 0)
        with patch("sve_runtime.gateway.request", return_value={"choices": "invalid", "usage": None}):
            with self.assertRaises(RemoteError): self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], body)
        with self.ledger.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM calls WHERE status='reserved'").fetchone()[0], 0)
    def test_scoped_hermes_inference_and_task_accounting(self):
        inst = self.c["hermes"]["instances"]["builder"]
        self.c["roles"]["builder"]["runtime"] = "hermes"
        inst["api_url"] = self.f.url
        def nested(body):
            return self.g.complete(os.environ[inst["gateway_key_env"]], {"model": body["model"], "messages": body["messages"]})
        self.f.hermes_callback = nested
        task = {"id": str(uuid.uuid4()), "role": "builder", "objective": "propose only", "payload": {}, "max_cost_usd": 5}
        out = self.w.execute(task)
        self.assertEqual(out["model"], "local-qwen")
        self.assertIsNone(self.ledger.binding("hermes:builder"))
        with self.ledger.connect() as db: ids = [r[0] for r in db.execute("SELECT task_id FROM calls")]
        self.assertEqual(ids, [task["id"]])
    def test_tailnet_provider_is_skipped_while_its_host_is_offline(self):
        import socket
        from sve_runtime import config as config_module
        from sve_runtime.config import choose, reachable
        self.c["providers"]["desk"] = {"kind": "openai", "enabled": True, "api_base": "http://100.64.0.13:8099/v1", "api_key_env": ""}
        self.c["models"]["desk-opus"] = {**self.c["models"][self.c["roles"]["architect"]["models"][0]], "provider": "desk"}
        self.c["roles"]["architect"]["models"].insert(0, "desk-opus")
        config_module._REACHABLE.clear()
        with patch.object(socket, "create_connection", side_effect=OSError("offline")):
            self.assertFalse(reachable(self.c, "desk-opus"))
            self.assertNotEqual(choose(self.c, "architect", alive=lambda a: reachable(self.c, a)), "desk-opus")
        config_module._REACHABLE.clear()
        with patch.object(socket, "create_connection") as connect:
            self.assertTrue(reachable(self.c, "desk-opus"))
            self.assertTrue(reachable(self.c, self.c["roles"]["architect"]["models"][1]))  # non-tailnet: never probed
            self.assertEqual(connect.call_count, 1)
        config_module._REACHABLE.clear()

    def test_worker_lanes_have_separate_budget_scopes(self):
        other = Worker(self.c, self.ledger, self.g)
        self.ledger.bind(self.w.scope, "lane-1", 1, "external")
        self.ledger.bind(other.scope, "lane-2", 1, "external")  # was BudgetError: one shared "worker" scope
        self.assertNotEqual(self.w.scope, other.scope)
        with self.assertRaises(RemoteError):
            self.g.lane(os.environ["GATEWAY_CLIENT_TOKEN"], "hermes:builder")

    def test_hive_protocol_in_system_prompt_and_raw_proposal_kept_on_violation(self):
        from sve_runtime.hive import PROTOCOL
        seen = []
        def chat(alias, system, payload):
            seen.append((system, payload))
            return {"choices": [{"message": {"content": "not json"}}], "usage": {}}
        with patch.object(self.w, "_chat", chat):
            out = self.w.execute({"id": str(uuid.uuid4()), "role": "architect", "objective": "x", "max_cost_usd": 1,
                                  "payload": {"ant_protocol": PROTOCOL, "hive": {"tail": False}}})
        self.assertIn("blind_spots_request", seen[0][0])
        self.assertEqual((out["proposal"], "ant_protocol" in out), ("not json", False))
        self.assertIn("JSON protocol", out["protocol_error"])
        self.assertEqual((out["repair"], len(seen)), ("not json", 2))
        self.assertIn("MUST be one nonempty JSON string, never an array", seen[1][1]["repair_instruction"])

    def test_protocol_array_blind_spots_gets_one_explicit_repair_without_coercion(self):
        from sve_runtime.hive import PROTOCOL
        bad = {k: ["step"] for k in PROTOCOL["required"]}
        bad["conclusion"] = "result"
        bad["blind_spots_request"] = ["missed " + str(i) for i in range(20)]
        raw = json.dumps(bad)
        good = json.dumps({k: "ok" if k in {"conclusion", "blind_spots_request"} else ["step"] for k in PROTOCOL["required"]})
        calls, replies = [], [raw, good]
        def chat(alias, system, payload):
            calls.append(payload); return {"choices": [{"message": {"content": replies.pop(0)}}], "usage": {}}
        with patch.object(self.w, "_chat", chat):
            out = self.w.execute({"id": str(uuid.uuid4()), "role": "architect", "objective": "x", "max_cost_usd": 1,
                                  "payload": {"ant_protocol": PROTOCOL, "hive": {"tail": False}}})
        self.assertEqual((out["proposal"], out["repair"], len(calls)), (raw, good, 2))
        self.assertEqual(out["ant_protocol"]["blind_spots_request"], "ok")
        self.assertNotIn("protocol_error", out)
        self.assertEqual(calls[1]["previous_reply"], raw)
        self.assertIn("blind_spots_request MUST", calls[1]["repair_instruction"])

    def test_protocol_repair_turn_and_busy_subscription_fallback(self):
        from sve_runtime.hive import PROTOCOL
        good = json.dumps({k: "ok" if k in {"conclusion", "blind_spots_request"} else ["step"] for k in PROTOCOL["required"]})
        pool = ["deepseek-chat", "openai-reasoning"]  # distinct providers; the first is a subscription
        for alias in pool:
            self.c["providers"][self.c["models"][alias]["provider"]]["enabled"] = True
        self.c["models"][pool[0]]["billing"] = "subscription"
        calls = []
        def chat(alias, system, payload):
            calls.append((alias, payload))
            if alias == pool[0]:
                raise RemoteError(429, "relay busy")
            return {"choices": [{"message": {"content": good if "protocol_violation" in payload else '{"conclusion": "too long"}'}}], "usage": {}}
        with patch.object(self.w, "_chat", chat), patch("sve_runtime.worker.reachable", lambda cfg, alias: True):
            out = self.w.execute({"id": str(uuid.uuid4()), "role": "architect", "objective": "x", "max_cost_usd": 1,
                                  "payload": {"data_class": "external", "ant_protocol": PROTOCOL, "hive": {"tail": False, "model": pool[0]}}})
        self.assertEqual([c[0] for c in calls], [pool[0], pool[1], pool[1]])  # busy subscription -> next provider -> one repair
        self.assertEqual((out["model"], out["ant_protocol"]["conclusion"], "protocol_error" in out), (pool[1], "ok", False))
        self.assertEqual(out["proposal"], '{"conclusion": "too long"}')

    def test_pinned_recovery_never_falls_back_to_another_model(self):
        pool = ["deepseek-chat", "openai-reasoning"]
        for alias in pool:
            self.c["providers"][self.c["models"][alias]["provider"]]["enabled"] = True
        self.c["models"][pool[0]]["billing"] = "subscription"
        calls = []
        def chat(alias, system, payload):
            calls.append(alias)
            raise RemoteError(429, "relay busy")
        with patch.object(self.w, "_chat", chat), patch("sve_runtime.worker.reachable", lambda cfg, alias: True):
            with self.assertRaises(RemoteError):
                self.w.execute({"id": str(uuid.uuid4()), "role": "architect", "objective": "x", "max_cost_usd": 1,
                                "payload": {"data_class": "external", "hive": {"tail": False, "model": pool[0], "pinned_model": True}}})
        self.assertEqual(calls, [pool[0]])

    def test_food_bound_call_reaches_the_model(self):
        from sve_runtime.food_agent import FoodSession
        grant = type("Grant", (), {"sha": "f" * 64})()
        self.ledger.bind(self.w.scope, "food-task", 1, "external")
        self.g.food_bindings[self.w.scope] = FoodSession("food-task", grant, self.c["digestion"]["agent"])
        canned = {"choices": [{"message": {"content": "ok"}}]}
        with patch.object(self.g, "_complete_once", lambda t, b, task_id=None, scope=None: canned):  # was TypeError: positional lambda
            self.assertEqual(self.g.complete(os.environ["GATEWAY_CLIENT_TOKEN"], {"model": "m", "messages": [{"role": "user", "content": "hi"}]}, scope=self.w.scope), canned)

    def test_hermes_without_active_task_denied(self):
        key = os.environ[self.c["hermes"]["instances"]["builder"]["gateway_key_env"]]
        with self.assertRaises(RemoteError): self.g.complete(key, {"model": "local-qwen", "messages": [{"role": "user", "content": "hi"}]})
    def test_interrupted_hermes_not_replayed(self):
        with self.assertRaises(ConfigError): self.w.execute({"id": "x", "role": "builder", "attempts": 2, "payload": {}})
    def test_local_only_panel_does_not_claim_quorum(self):
        self.ledger.bind(self.w.scope, "review", 3, "private")
        out = self.w.review({"id": "review", "payload": {}}, "private")
        self.assertEqual(out["independent_families"], 1)
        self.assertEqual(out["policy_recommendation"], "quarantine")
        self.assertNotIn("adjudicator", out)
    def test_provision_is_repeatable_without_duplicate_agents_or_keys(self):
        self.c["paperclip"]["roles"] = ["architect", "builder"]
        out = provision(self.c, self.tmp.name, token="fixture")
        self.assertEqual(out["agents"], 2)
        first = json.loads((Path(self.tmp.name) / "runtime/paperclip/agents.json").read_text())
        provision(self.c, self.tmp.name, token="fixture")
        second = json.loads((Path(self.tmp.name) / "runtime/paperclip/agents.json").read_text())
        self.assertEqual(first, second); self.assertEqual(len(self.f.agents), 2)
    def test_http_auth_and_buffered_sse(self):
        from types import SimpleNamespace
        app = SimpleNamespace(cfg=self.c, ledger=self.ledger, gateway=self.g, bridge=self.bridge, stop=threading.Event())
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(app))
        t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with self.assertRaises(RemoteError): request(base + "/v1/operations", "wrong")
            ans = request(base + "/v1/models", os.environ["GATEWAY_CLIENT_TOKEN"])
            self.assertIn("local-qwen", [x["id"] for x in ans["data"]])
            raw = json.dumps({"model": "local-qwen", "messages": [{"role": "user", "content": "hi"}], "stream": True}).encode()
            req = urllib.request.Request(base + "/v1/chat/completions", data=raw, headers={"Authorization": "Bearer " + os.environ["GATEWAY_CLIENT_TOKEN"], "Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r: stream = r.read().decode()
            self.assertIn("data: [DONE]", stream); self.assertIn("chat.completion.chunk", stream)
            answer = {"model": "local-qwen", "choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "call-1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}]}
            with patch.object(self.g, "complete", return_value=answer):
                with urllib.request.urlopen(req) as r: stream = r.read().decode()
            first = json.loads(stream.splitlines()[0].removeprefix("data: "))
            self.assertEqual(first["choices"][0]["delta"]["tool_calls"][0]["index"], 0)
            self.assertIn('"finish_reason": "tool_calls"', stream)
        finally:
            server.shutdown(); server.server_close(); t.join()


class RenderTests(unittest.TestCase):
    def test_secret_scope_compose_and_repeatable_init(self):
        import shutil
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {}, clear=True):
            root = Path(d)
            shutil.copytree(ROOT / "config", root / "config", ignore=shutil.ignore_patterns("colony.yaml"))
            shutil.copytree(ROOT / "deploy", root / "deploy")
            init(root)
            first = (root / ".env").read_text(); init(root)
            self.assertEqual(first, (root / ".env").read_text())
            load(root / "config/colony.yaml", secrets=True)
            manifest = yaml.safe_load((root / "docker-compose.yml").read_text())
            self.assertEqual(manifest["services"]["paperclip"]["build"]["target"], "production")
            human = os.environ["COLONY_HUMAN_TOKEN"]
            self.assertNotIn(human, (root / "runtime/integration.env").read_text())
            self.assertNotIn(human, (root / "runtime/providers.env").read_text())
            self.assertNotIn(human, (root / "docker-compose.yml").read_text())
            self.assertIn("http://integration:8090", manifest["services"]["paperclip"]["environment"]["PAPERCLIP_HTTP_ADAPTER_PRIVATE_ENDPOINT_ALLOWLIST"])
            self.assertTrue(any(x == "./runtime/paperclip:/app/runtime/paperclip:ro" for x in manifest["services"]["integration"]["volumes"]))


class BackupTests(unittest.TestCase):
    def test_incomplete_checksum_manifest_is_refused_before_database_access(self):
        from sve_runtime.backup import restore_test, sha256_file
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path / "manifest.json").write_text("{}")
            (path / "SHA256SUMS").write_text(sha256_file(path / "manifest.json") + "  manifest.json\n")
            with patch("sve_runtime.backup.docker") as command:
                with self.assertRaises(ConfigError): restore_test(path, path)
                command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
