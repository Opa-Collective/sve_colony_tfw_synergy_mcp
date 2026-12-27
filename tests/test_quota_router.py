import tempfile
import unittest
from pathlib import Path
from sve_runtime.quota_router import route


class FakePaperclip:
    def __init__(self, used):
        self.used = used
        self.agents = [
            {"id": "a1", "name": "SVE-builder", "adapterType": "http", "status": "idle"},
            {"id": "a2", "name": "SVE-builder-codex-user", "adapterType": "codex_local", "status": "idle"},
            {"id": "a3", "name": "SVE-verifier", "adapterType": "http", "status": "idle"},
            {"id": "a4", "name": "SVE-verifier-claude-user", "adapterType": "claude_local", "status": "paused"},
            {"id": "a5", "name": "SVE-janitor-copilot-user", "adapterType": "opencode_local", "status": "idle"},
        ]
        self.issues = {"i1": "a2", "i2": "a2"}
        self.calls = []

    def __call__(self, path, body=None, method="GET"):
        self.calls.append((method, path))
        if path.endswith("/costs/quota-windows"):
            return [{"provider": p, "ok": True, "windows": [{"usedPercent": u}, {"usedPercent": None}]} for p, u in self.used.items()]
        if path.endswith("/agents"):
            return self.agents
        if "/issues?" in path:
            agent = path.split("assigneeAgentId=")[1].split("&")[0]
            return [{"id": i} for i, a in self.issues.items() if a == agent]
        if path.startswith("/api/issues/"):
            self.issues[path.rsplit("/", 1)[1]] = body["assigneeAgentId"]
        for a in self.agents:
            if path == f"/api/agents/{a['id']}/pause":
                a["status"] = "paused"
            if path == f"/api/agents/{a['id']}/resume":
                a["status"] = "idle"


class QuotaRouterTests(unittest.TestCase):
    def test_pause_handoff_and_resume_only_own(self):
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "paused.json"
            pc = FakePaperclip({"openai": 85, "anthropic": 10})
            r = route(pc, "c1", state)
            self.assertEqual([x["agent"] for x in r["actions"]], ["SVE-builder-codex-user"])
            self.assertEqual(pc.issues, {"i1": "a1", "i2": "a1"})
            self.assertEqual(pc.agents[3]["status"], "paused")  # paused by the human, left alone
            self.assertFalse(any("a5" in p for _, p in pc.calls))  # no quota data: untouched
            pc.used = {"openai": 20, "anthropic": 10}
            r = route(pc, "c1", state)
            self.assertEqual(r["actions"], [{"agent": "SVE-builder-codex-user", "action": "resumed", "used_percent": 20}])
            self.assertEqual(pc.agents[1]["status"], "idle")
            self.assertEqual(route(pc, "c1", state)["actions"], [])
