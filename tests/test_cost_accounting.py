import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from sve_runtime.cost_accounting import classify_task, paperclip_event
from sve_runtime.ledger import Ledger
from sve_runtime.paperclip import hive_autopilot, report_costs


POLICY = {"daily_usd": 10, "monthly_usd": 100, "default_task_usd": 5, "max_call_usd": 5,
          "max_calls_per_task": 10, "max_inflight": 10, "accounting_timezone": "UTC",
          "unknown_usage": "charge_reservation"}


class CostAccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = Ledger(Path(self.tmp.name) / "runtime.sqlite3", POLICY)
        self.cfg = {"models": {
            "paid": {"provider": "deepseek", "billing": "api"},
            "included": {"provider": "desk", "billing": "subscription"},
        }}

    def tearDown(self):
        self.tmp.cleanup()

    def charge(self, task, model, amount, usage=None):
        call = self.ledger.reserve(task=task, scope="worker", model=model, amount=amount)
        self.ledger.settle(call, amount, usage or {"prompt_tokens": 10, "completion_tokens": 2})

    def test_paid_cost_is_priced_and_projects_nonzero_cents(self):
        self.charge("t", "paid", 0.001)
        record = classify_task(self.cfg, self.ledger, "t", expected_inference=True)[0]
        event = paperclip_event(record, agent_id="a", issue_id="i")
        self.assertEqual(record["status"], "PRICED")
        self.assertEqual(event["costStatus"], "reported")
        self.assertEqual(event["costCents"], 1)
        self.assertEqual(event["billingType"], "metered_api")

    def test_company_rollup_omits_issue_attribution(self):
        self.charge("t", "paid", 0.001)
        record = classify_task(self.cfg, self.ledger, "t", expected_inference=True)[0]
        event = paperclip_event(record, agent_id="a")
        self.assertNotIn("issueId", event)

    def test_missing_mapping_and_bypass_are_never_zero_verified(self):
        self.charge("unknown", "removed-alias", 0.2)
        unpriced = classify_task(self.cfg, self.ledger, "unknown", expected_inference=True)[0]
        bypass = classify_task(self.cfg, self.ledger, "missing", expected_inference=True)[0]
        self.assertEqual((unpriced["status"], unpriced["cost_usd"]), ("UNPRICED", None))
        self.assertEqual((bypass["status"], bypass["cost_usd"]), ("BYPASS", None))
        self.assertEqual(paperclip_event(unpriced, agent_id="a", issue_id="i")["costStatus"], "unpriced")
        self.assertEqual(paperclip_event(bypass, agent_id="a", issue_id="i")["costStatus"], "unpriced")

    def test_subscription_and_non_llm_zero_are_explicit(self):
        self.charge("subscription", "included", 0.4)
        subscription = classify_task(self.cfg, self.ledger, "subscription", expected_inference=True)[0]
        non_llm = classify_task(self.cfg, self.ledger, "wasm", expected_inference=False)[0]
        self.assertEqual((subscription["status"], subscription["cost_usd"]), ("ZERO_VERIFIED", 0.0))
        self.assertEqual((non_llm["status"], non_llm["cost_usd"]), ("ZERO_VERIFIED", 0.0))
        self.assertEqual(subscription["budget_estimate_usd"], 0.4)

    def test_reporter_skips_recorded_codes(self):
        self.charge("t", "paid", 0.2)
        calls = []
        req = lambda path, body, method: calls.append((path, body, method)) or {"id": "event"}
        first = report_costs(req, self.cfg, self.ledger, company_id="c", agent_id="a", issue_id="i", tasks=[("t", True)])
        second = report_costs(req, self.cfg, self.ledger, company_id="c", agent_id="a", issue_id="i", tasks=[("t", True)], reported=first["sent"])
        self.assertTrue(first["complete"] and second["complete"])
        self.assertEqual(len(calls), 1)

    def test_autopilot_backfills_unattributed_hive_costs_once(self):
        task = str(uuid.uuid4())
        self.charge(task, "paid", 0.2)
        mission = {"id": str(uuid.uuid4()), "source": None, "reported": False,
                   "status": "candidate_ready", "current_stage": 0,
                   "stages": [{"members": [{"task_id": task, "class": "reader", "result": {"status": "completed"}}], "tails": []}]}

        class Ants:
            @staticmethod
            def get(_): return {"runtime": "llm"}

        class FakeHive:
            ants = Ants()
            def __init__(self, *_): self.mission = mission
            def list(self): return [{"id": mission["id"]}]
            def get(self, _): return self.mission
            def _mutate(self, _id, _event, _detail, apply):
                apply(self.mission)
                return self.mission

        root = Path(self.tmp.name)
        registry = root / "runtime/paperclip/agents.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"company_id": str(uuid.uuid4()), "agents": {str(uuid.uuid4()): {"role": "hive"}}}))
        cfg = {"models": self.cfg["models"], "budgets": POLICY, "deployment": {"state_dir": str(root)},
               "paperclip": {"host_url": "http://paperclip", "report_estimated_costs": True}}
        calls = []
        request = lambda _url, _token, body=None, method="GET", timeout=30: calls.append((body, method)) or {"id": "event"}
        with patch.dict("os.environ", {"PAPERCLIP_BOARD_TOKEN": "token"}), patch("sve_runtime.hive.Hive", FakeHive), patch("sve_runtime.paperclip.request", request):
            hive_autopilot(cfg, root)
            hive_autopilot(cfg, root)
        self.assertTrue(mission["costs_reported"])
        self.assertEqual(mission["cost_accounting"]["PRICED"], 1)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("issueId", calls[0][0])
        self.assertEqual(calls[0][0]["costStatus"], "reported")


if __name__ == "__main__":
    unittest.main()
