import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sve_runtime.config import load
from sve_runtime.hive import Hive
from sve_runtime.paperclip import HIVE_DOC, Bridge, hive_autopilot
from tests.test_hive import FakeCore

ROOT = Path(__file__).resolve().parent.parent
MISSION = """```yaml
name: probe-cantgboost
objective: Map the module boundaries and verify them independently.
complexity: low
risk: low
max_cost_usd: 1
stages:
  - id: map
    ants: [{class: architect, objective: Map modules, attempt_key: desk:map}]
  - id: verify
    ants: [{class: verifier, objective: Verify the map, attempt_key: desk:verify}]
```"""


class FakePaperclip:
    """Issue, documents (revisioned) and interaction cards, as the Paperclip REST API exposes them."""
    def __init__(self):
        self.issue = {"id": "11111111-1111-4111-8111-111111111111", "title": "Improve CANTGBoost", "description": "Find the next improvements", "labels": [{"name": "sve:external"}]}
        self.revisions, self.cards, self.comments, self.patches, self.costs = [], [], [], [], []

    def __call__(self, path, body=None, method="GET"):
        iid = self.issue["id"]
        if path == f"/api/issues/{iid}" and method == "GET":
            return self.issue
        if path == f"/api/issues/{iid}" and method == "PATCH":
            self.patches.append(body); return self.issue
        if path == f"/api/issues/{iid}/documents":
            return [{"key": HIVE_DOC}] if self.revisions else []
        if path == f"/api/issues/{iid}/documents/{HIVE_DOC}/revisions":
            return list(self.revisions)
        if path == f"/api/issues/{iid}/documents/{HIVE_DOC}" and method == "PUT":
            self.revisions.append({"id": f"r{len(self.revisions) + 1}", "revisionNumber": len(self.revisions) + 1, "body": body["body"], "createdByAgentId": "a", "createdByUserId": None})
            return {"latestRevisionId": self.revisions[-1]["id"]}
        if path == f"/api/issues/{iid}/interactions" and method == "GET":
            return list(self.cards)
        if path == f"/api/issues/{iid}/interactions" and method == "POST":
            self.cards.append({"id": f"c{len(self.cards) + 1}", "status": "pending", "resolvedByUserId": None, **body}); return self.cards[-1]
        if path == f"/api/issues/{iid}/comments":
            self.comments.append(body["body"]); return {}
        if path == "/api/companies/22222222-2222-4222-8222-222222222222/cost-events":
            self.costs.append(body); return {"id": str(len(self.costs))}
        raise AssertionError((method, path))


class HiveDeskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config").mkdir()
        registry = self.root / "runtime/paperclip/agents.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"company_id": "22222222-2222-4222-8222-222222222222",
                                        "agents": {"33333333-3333-4333-8333-333333333333": {"role": "hive"}}}))
        (self.root / "config/ants.yaml").write_text("""
ant_classes:
  architect: {role: architect, runtime: llm, capabilities: [plan], max_parallel: 2}
  verifier: {role: verifier, runtime: llm, capabilities: [verify], max_parallel: 2}
""")
        self.cfg = load(ROOT / "config/colony.example.yaml")
        self.cfg["deployment"]["state_dir"] = "state"
        self.cfg["roles"]["hive"] = {"runtime": "llm", "models": self.cfg["roles"]["architect"]["models"], "max_cost_usd": 1}
        self.pc, self.core, self.prompts = FakePaperclip(), FakeCore(), []
        reply = {"choices": [{"message": {"content": MISSION}}]}
        gateway = type("G", (), {"complete": lambda _, token, body, **k: self.prompts.append(body) or reply})()
        self.bridge = Bridge(self.cfg, self.root, None, type("W", (), {"gateway": gateway})(), state=self.root / "state")
        self.env = patch.dict(os.environ, {"GATEWAY_CLIENT_TOKEN": "g", "PAPERCLIP_BOARD_TOKEN": "b"}); self.env.start()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def autopilot(self):
        with patch("sve_runtime.paperclip.request", lambda url, token, body=None, method="GET", timeout=30: self.pc(url.split("3100", 1)[1], body, method)), \
             patch.object(Hive, "_call", lambda _, path, body=None, method="GET", human=False: self.core(path, body, method, human)):
            return hive_autopilot(self.cfg, self.root)

    def accept(self):
        self.pc.cards[-1].update(status="accepted", resolvedByUserId="user-1")
        return self.bridge.run_hive(self.pc.issue, self.pc)

    def test_issue_to_confirmed_mission_to_reported_candidate(self):
        self.assertEqual(self.bridge.run_hive(self.pc.issue, self.pc)["status"], "drafted")
        card = self.pc.cards[-1]
        self.assertEqual((card["resolverPolicy"], card["payload"]["target"]["revisionId"]), ("human_only", "r1"))
        self.assertEqual(self.bridge.run_hive(self.pc.issue, self.pc)["status"], "awaiting_confirmation")
        mission_id = self.accept()["mission"]
        hive = Hive(self.cfg, self.root)
        self.assertEqual(hive.get(mission_id)["data_class"], "external")  # from the issue label, not the model
        with self.assertRaises(Exception):
            hive.step(mission_id)  # not stepped before the host verifies the human confirmation
        self.autopilot()
        self.assertTrue(hive.get(mission_id)["authorized"])
        while hive.get(mission_id)["status"] == "active":
            for stage in hive.get(mission_id)["stages"]:
                for member in stage["members"] + stage["tails"]:
                    if member["task_id"] in self.core.tasks and self.core.tasks[member["task_id"]]["status"] == "pending":
                        self.core.finish(member["task_id"], "1")
            self.autopilot()
        self.assertEqual(self.pc.patches[-1]["status"], "in_review")
        self.assertIn("candidate_ready", self.pc.patches[-1]["comment"])
        self.assertEqual(self.autopilot(), [])  # reported once

    def test_plan_changed_after_acceptance_is_blocked(self):
        self.bridge.run_hive(self.pc.issue, self.pc)
        mission_id = self.accept()["mission"]
        self.pc.revisions[0]["body"] = MISSION.replace("Map modules", "Delete everything")
        self.autopilot()
        self.assertEqual(Hive(self.cfg, self.root).get(mission_id)["status"], "blocked")
        self.assertEqual(self.pc.patches[-1]["status"], "blocked")

    def test_human_edit_is_confirmed_as_written_without_redrafting(self):
        self.pc.revisions.append({"id": "r1", "revisionNumber": 1, "body": MISSION.replace("Map modules", "Map modules by hand"), "createdByAgentId": None, "createdByUserId": "user-1"})
        self.bridge.run_hive(self.pc.issue, self.pc)
        self.assertEqual(self.prompts, [])
        self.assertIn("Map modules by hand", self.pc.revisions[-1]["body"])
