import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from sve_runtime.config import ConfigError, load
from sve_runtime.hive import AntRegistry, Hive, digest, objective_digest, validate_protocol
from sve_runtime.worker import ant_protocol


ROOT = Path(__file__).resolve().parent.parent


class FakeCore:
    def __init__(self):
        self.events, self.traces, self.tasks, self.claims, self.artifacts = [], {}, {}, [], {}

    def __call__(self, path, body, method, human):
        self.events.append((method, path, body, human))
        if path.startswith("/v1/claims?"):
            tags = parse_qs(urlsplit(path).query).get("tags", [""])[0].split(",")
            return {"claims": [x for x in reversed(self.claims) if set(tags) <= set(x["tags"])]}
        if path == "/v1/claims" and method == "POST":
            claim = {"id": str(uuid.uuid4()), **body}
            self.claims.append(claim)
            return {"id": claim["id"]}
        if path == "/v1/tfw/create" and method == "POST":
            id_ = str(uuid.uuid4())
            self.traces[id_] = {"id": id_, "revision": 0, "plan_approved": False, **body}
            return self.traces[id_]
        if path.startswith("/v1/tfw/by-task/"):
            task_id = path.rsplit("/", 1)[-1]
            return {"trace": next((x for x in self.traces.values() if x["packet"]["id"] == task_id), None)}
        if path.startswith("/v1/tfw/"):
            parts = path.split("/")
            trace = self.traces[parts[3]]
            if len(parts) == 5 and parts[4] == "approve-plan":
                trace.update(plan_approved=True, revision=trace["revision"] + 1)
                packet = trace["packet"]
                self.tasks[packet["id"]] = {**packet, "status": "pending", "result": {}}
            return trace
        if path.startswith("/v1/tasks/"):
            return self.tasks[path.rsplit("/", 1)[-1]]
        if path.startswith("/v1/artifacts/"):
            return self.artifacts[path.rsplit("/", 1)[-1]]
        raise AssertionError((method, path))

    def finish_wasm(self, task_id, output):
        execution = {"output_sha256": digest(output)}
        record = {"execution": execution}
        self.artifacts.update({execution["output_sha256"]: output, digest(record): record})
        self.finish(task_id, "1")
        self.tasks[task_id]["result"].update(result_artifact_sha256=digest(record), provider_family="wasm")

    def finish(self, task_id, seed, *, status="needs_human", valid=True):
        protocol = {"conclusion": "bounded result", "verification_steps": ["inspect exact artifact"], "checks_run": [],
                    "unchecked": ["live environment"], "uncertainty": ["fixture"], "counterexamples": [],
                    "blind_spots_request": "What relevant issue did I miss?", "task_reframe": ["ask for a falsifier first"] if seed == "1" else []}
        if self.tasks[task_id]["kind"] == "hive-socratic-tail":
            protocol.update(missed=[], contradictions=[], additional_checks=["compare sealed peer hashes"])
        if not valid:
            protocol.pop("verification_steps")
        self.tasks[task_id].update(status=status, result={"result_artifact_sha256": seed * 64, "provider_family": "local", "ant_protocol": protocol})


class HiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config").mkdir()
        (self.root / "config/ants.yaml").write_text("""
ant_classes:
  architect: {role: architect, runtime: llm, capabilities: [plan], max_parallel: 3, optimal: 2}
  historian: {role: historian, runtime: llm, capabilities: [trace], max_parallel: 2}
  verifier: {role: verifier, runtime: llm, capabilities: [verify], max_parallel: 2}
  ant: {role: anthill, runtime: wasm, capabilities: [compute], max_parallel: 8, optimal: 4}
""")
        self.cfg = load(ROOT / "config/colony.example.yaml")
        self.cfg["roles"]["anthill"] = {"runtime": "wasm", "models": [], "max_cost_usd": 1}
        self.cfg["deployment"]["state_dir"] = "state"
        self.core = FakeCore()
        self.hive = Hive(self.cfg, self.root, transport=self.core)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, repeat="Calibration deliberately rechecks the exact negative with an independent verifier"):
        return {"name": "calibration", "objective": "Exercise the bounded hive protocol", "data_class": "private",
                "constraints": ["No canonical mutation or deployment"], "stages": [
                    {"id": "fanout", "ants": [
                        {"class": "architect", "objective": "Return the expected negative probe", "attempt_key": "calibration:memory", "memory_outcome": "negative_result"},
                        {"class": "historian", "objective": "Independently inspect trace continuity", "attempt_key": "calibration:trace"}]},
                    {"id": "verify", "ants": [{"class": "verifier", "objective": "Verify sealed outputs and memory reuse",
                                                   "attempt_key": "calibration:memory", **({"repeat_rationale": repeat} if repeat else {})}]}
                ]}

    def recovery_spec(self):
        spec = self.spec()
        ant = spec["stages"][0]["ants"][0]
        ant.update(memory_outcome="experiment", models=["local-qwen"])
        ant["recovery"] = {"hypothesis_id": "H8", "objective_sha256": objective_digest(ant["objective"]),
                           "prior_artifact_sha256": "b" * 64, "prior_provider_family": "deepseek",
                           "max_transport_retries": 1, "max_model_substitutions": 1,
                           "required_content_sections": ["construction", "falsifier"]}
        spec["stages"][0]["quorum"] = 1
        return spec

    def test_batch_fanout_reciprocal_tails_memory_and_verifier(self):
        mission = self.hive.create(self.spec())
        mission = self.hive.step(mission["id"])
        self.assertEqual(mission["stages"][0]["status"], "running")
        approvals = [i for i, event in enumerate(self.core.events) if event[0] == "POST" and event[1].endswith("/approve-plan")]
        first_wait = next((i for i, event in enumerate(self.core.events) if event[1].startswith("/v1/tasks/")), 10**6)
        self.assertEqual(len(approvals), 2)
        self.assertLess(max(approvals), first_wait)

        for index, member in enumerate(mission["stages"][0]["members"], 1):
            self.core.finish(member["task_id"], str(index))
        mission = self.hive.step(mission["id"])
        self.assertEqual(mission["stages"][0]["status"], "tails_running")
        self.assertEqual(len(mission["stages"][0]["tails"]), 2)
        self.assertEqual({x["claim_type"] for x in self.core.claims}, {"experiment", "negative_result"})
        for index, tail in enumerate(mission["stages"][0]["tails"], 3):
            packet = self.core.traces[tail["trace_id"]]["packet"]
            self.assertEqual(len(packet["payload"]["hive"]["peer_first_passes"]), 1)
            self.assertIn("protocol", packet["payload"]["hive"]["peer_first_passes"][0])
            self.core.finish(tail["task_id"], str(index))

        mission = self.hive.step(mission["id"])
        self.assertEqual(mission["current_stage"], 1)
        mission = self.hive.step(mission["id"])
        verifier = mission["stages"][1]["members"][0]
        packet = self.core.traces[verifier["trace_id"]]["packet"]
        self.assertTrue(packet["payload"]["hive"]["semantic_memory"])
        memory = packet["payload"]["hive"]["semantic_memory"][0]["metadata"]
        self.assertEqual(memory["outcome"], "negative_result")
        self.assertIn("verification_steps", memory["ant_protocol"])
        self.assertTrue(packet["payload"]["hive"]["upstream_results"])
        self.assertEqual(packet["payload"]["builder_provider_families"], ["local"])
        self.core.finish(verifier["task_id"], "5")
        mission = self.hive.step(mission["id"])
        self.assertEqual(mission["status"], "candidate_ready")
        self.assertFalse(any("/accept" in event[1] or "/review" in event[1] for event in self.core.events))

    def test_prior_negative_requires_repeat_rationale_before_trace_creation(self):
        self.core.claims.append({"id": "old", "claim_type": "negative_result", "statement": "old", "source_refs": ["a" * 64],
                                 "tags": ["hive-attempt:calibration:memory", "hive-data:private"], "metadata": {}})
        mission = self.hive.create(self.spec(repeat=""))
        with self.assertRaisesRegex(ConfigError, "repeat_rationale"):
            self.hive.step(mission["id"])
        self.assertFalse(self.core.traces)

    def test_malformed_or_quarantined_result_records_negative_and_blocks(self):
        for status, valid in (("needs_human", False), ("quarantined", True)):
            with self.subTest(status=status, valid=valid):
                root = self.root / (status + str(valid))
                root.mkdir()
                (root / "config").mkdir()
                (root / "config/ants.yaml").write_text((self.root / "config/ants.yaml").read_text())
                cfg = dict(self.cfg); cfg["deployment"] = {**self.cfg["deployment"], "state_dir": "state"}
                core, hive = FakeCore(), Hive(cfg, root, transport=None)
                hive.transport = core
                mission = hive.step(hive.create(self.spec())["id"])
                for index, member in enumerate(mission["stages"][0]["members"], 1):
                    core.finish(member["task_id"], str(index), status=status if index == 1 else "needs_human", valid=valid if index == 1 else True)
                mission = hive.step(mission["id"])
                successor = mission["stages"][0]["members"][-1]  # the failed ant hands its remains to one successor
                self.assertEqual((successor["ant"], successor["predecessor"]["ant"], mission["stages"][0]["status"]), ("SVE-ARCHITECT-1-R", "SVE-ARCHITECT-1", "pending"))
                core.artifacts["1" * 64] = {"proposal": "half-done reasoning"}
                mission = hive.step(mission["id"])
                packet = [e[2]["packet"] for e in core.events if e[1] == "/v1/tfw/create"][-1]
                self.assertEqual(packet["payload"]["hive"]["predecessor"]["raw_output"], "half-done reasoning")
                self.assertIn("Successor of SVE-ARCHITECT-1", packet["payload"]["hive"]["repeat_rationale"])
                core.finish(successor["task_id"], "3", status="quarantined")
                mission = hive.step(mission["id"])
                self.assertEqual(mission["status"], "blocked")  # only one relay per ant: a failed successor blocks
                self.assertEqual(mission["stages"][0]["status"], "blocked")
                self.assertFalse(mission["stages"][0]["tails"])
                self.assertIn("negative_result", {x["claim_type"] for x in core.claims})

    def test_partial_trace_creation_and_approval_resume_without_duplicates(self):
        mission = self.hive.create(self.spec())
        calls = {"create": 0}
        def fail_second_create(path, body, method, human):
            if path == "/v1/tfw/create":
                calls["create"] += 1
                if calls["create"] == 2:
                    raise RuntimeError("simulated interruption")
            return self.core(path, body, method, human)
        self.hive.transport = fail_second_create
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            self.hive.step(mission["id"])
        interrupted = self.hive.get(mission["id"])
        self.assertIsNotNone(interrupted["stages"][0]["members"][0]["trace_id"])
        self.assertIsNone(interrupted["stages"][0]["members"][1]["trace_id"])

        approvals = {"count": 0}
        def fail_second_approval(path, body, method, human):
            if path.endswith("/approve-plan"):
                approvals["count"] += 1
                if approvals["count"] == 2:
                    raise RuntimeError("simulated approval interruption")
            return self.core(path, body, method, human)
        self.hive.transport = fail_second_approval
        with self.assertRaisesRegex(RuntimeError, "approval interruption"):
            self.hive.step(mission["id"])
        self.hive.transport = self.core
        resumed = self.hive.step(mission["id"])
        self.assertEqual(resumed["stages"][0]["status"], "running")
        self.assertEqual(len(self.core.traces), 2)
        self.assertEqual(len(self.core.tasks), 2)

    def test_remote_trace_creation_crash_is_reconciled_by_task_id(self):
        mission = self.hive.create(self.spec())
        interrupted = {"done": False}
        def lose_create_response(path, body, method, human):
            result = self.core(path, body, method, human)
            if path == "/v1/tfw/create" and not interrupted["done"]:
                interrupted["done"] = True
                raise RuntimeError("response lost after commit")
            return result
        self.hive.transport = lose_create_response
        with self.assertRaisesRegex(RuntimeError, "response lost"):
            self.hive.step(mission["id"])
        self.assertEqual(len(self.core.traces), 1)
        self.hive.transport = self.core
        resumed = self.hive.step(mission["id"])
        self.assertEqual(resumed["stages"][0]["status"], "running")
        self.assertEqual(len(self.core.traces), 2)

    def test_journal_is_hash_chained_and_immutable(self):
        mission = self.hive.create(self.spec())
        with self.hive.db() as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE mission_events SET body='{}' WHERE mission_id=?", (mission["id"],))
            db.execute("UPDATE missions SET snapshot='{}' WHERE id=?", (mission["id"],))
            db.commit()
        with self.assertRaises(ConfigError):
            self.hive.get(mission["id"])

    def test_ant_registry_and_protocol_fail_fast(self):
        self.assertEqual(AntRegistry(self.root / "config/ants.yaml", self.cfg).get("architect")["role"], "architect")
        good = {"conclusion": "ok", "verification_steps": ["run tests"], "checks_run": [], "unchecked": ["live"],
                "uncertainty": [], "counterexamples": [], "blind_spots_request": "What relevant issue did I miss?", "task_reframe": []}
        self.assertEqual(ant_protocol(json.dumps(good)), good)
        with self.assertRaises(ConfigError):
            ant_protocol('{"conclusion":"incomplete"}')
        with self.assertRaises(ConfigError):
            ant_protocol(json.dumps(good), tail=True)
        self.assertEqual(ant_protocol("```json\n" + json.dumps(good) + "\n```"), good)

    def test_recovery_binds_exact_objective_model_and_content_receipt(self):
        spec = self.recovery_spec()
        recovery = spec["stages"][0]["ants"][0]["recovery"]
        mission = self.hive.step(self.hive.create(spec)["id"])
        member = mission["stages"][0]["members"][0]
        packet = self.core.traces[member["trace_id"]]["packet"]
        self.assertEqual(packet["payload"]["hive"]["objective_sha256"], recovery["objective_sha256"])
        self.assertEqual(packet["payload"]["hive"]["recovery"], recovery)
        self.assertTrue(packet["payload"]["hive"]["pinned_model"])
        good = {"conclusion": "ok", "verification_steps": ["run"], "checks_run": [], "unchecked": [],
                "uncertainty": [], "counterexamples": [], "blind_spots_request": "missed?", "task_reframe": [],
                "content_receipt": {"hypothesis_id": "H8", "objective_sha256": recovery["objective_sha256"],
                                    "addressed": ["construction"], "unresolved": ["falsifier"]}}
        self.assertEqual(validate_protocol(good, recovery=recovery)["content_receipt"], good["content_receipt"])
        with self.assertRaisesRegex(ConfigError, "partition"):
            validate_protocol({**good, "content_receipt": {**good["content_receipt"], "unresolved": []}}, recovery=recovery)
        broken = self.recovery_spec()
        broken["stages"][0]["ants"][0]["objective"] += " changed"
        with self.assertRaisesRegex(ConfigError, "objective_sha256"):
            self.hive.build(broken)

    def test_recovery_invalid_content_does_not_model_shop_and_food_cap_is_unresolved(self):
        for budget in (False, True):
            with self.subTest(budget=budget):
                root = self.root / ("budget" if budget else "content")
                root.mkdir(); (root / "config").mkdir()
                (root / "config/ants.yaml").write_text((self.root / "config/ants.yaml").read_text())
                core, hive = FakeCore(), Hive(self.cfg, root, transport=None)
                hive.transport = core
                spec = self.recovery_spec()
                if budget:
                    spec["stages"][0]["ants"][0]["memory_outcome"] = "negative_result"
                mission = hive.step(hive.create(spec)["id"])
                recovery, other = mission["stages"][0]["members"]
                core.finish(recovery["task_id"], "1")
                protocol = core.tasks[recovery["task_id"]]["result"]["ant_protocol"]
                protocol["content_receipt"] = {"hypothesis_id": "H8", "objective_sha256": recovery["recovery"]["objective_sha256"],
                                               "addressed": ["construction"], "unresolved": ["falsifier"]}
                if budget:
                    core.tasks[recovery["task_id"]]["result"]["food_access"] = {"budget_exhausted": True}
                core.finish(other["task_id"], "2")
                sealed = hive.step(mission["id"])
                first = sealed["stages"][0]["members"][0]
                self.assertEqual(len(sealed["stages"][0]["members"]), 2)
                self.assertEqual(first["result"]["evidence_status"], "unresolved_budget" if budget else "invalid_content")
                self.assertEqual((sealed["status"], sealed["stages"][0]["status"]), ("blocked", "blocked"))
                claim = next(x for x in core.claims if "hive-task:" + recovery["task_id"] in x["tags"])
                if budget:
                    self.assertEqual(claim["claim_type"], "experiment")
                    self.assertEqual(claim["metadata"]["evidence_status"], "unresolved_budget")
                else:
                    repeated = hive.create(self.recovery_spec())
                    with self.assertRaisesRegex(ConfigError, "model-shopping"):
                        hive.step(repeated["id"])

    def test_recovery_gets_one_transport_retry_then_blocks(self):
        mission = self.hive.step(self.hive.create(self.recovery_spec())["id"])
        recovery, other = mission["stages"][0]["members"]
        self.core.finish(recovery["task_id"], "1", status="quarantined")
        self.core.finish(other["task_id"], "2")
        self.core.artifacts["1" * 64] = {"message": "transport failed"}
        mission = self.hive.step(mission["id"])
        self.assertEqual((mission["stages"][0]["status"], len(mission["stages"][0]["members"])), ("pending", 3))
        successor = mission["stages"][0]["members"][-1]
        self.assertEqual(successor["models"], recovery["models"])
        mission = self.hive.step(mission["id"])
        self.core.finish(successor["task_id"], "3", status="quarantined")
        mission = self.hive.step(mission["id"])
        self.assertEqual((mission["status"], mission["stages"][0]["status"], len(mission["stages"][0]["members"])),
                         ("blocked", "blocked", 3))

    def test_constraints_require_nonempty_strings(self):
        for constraints in ("not-a-list", ["valid", {"key": "value"}], [""]):
            with self.subTest(constraints=constraints), self.assertRaisesRegex(ConfigError, "constraints"):
                self.hive.build({**self.spec(), "constraints": constraints})

    def test_ant_instances_from_count_and_reframes_reach_the_mission(self):
        spec = self.spec()
        spec["stages"][0]["ants"][0]["count"] = "auto"
        mission = self.hive.create(spec)
        self.assertEqual([m["ant"] for m in mission["stages"][0]["members"]], ["SVE-ARCHITECT-1", "SVE-ARCHITECT-2", "SVE-HISTORIAN-1"])
        spec["stages"][0]["ants"][0]["count"] = "max"
        self.assertEqual(len(self.hive.create(spec)["stages"][0]["members"]), 4)
        spec["stages"][0]["ants"][0]["count"] = 4
        with self.assertRaises(ConfigError):
            self.hive.create(spec)
        mission = self.hive.step(mission["id"])
        for index, member in enumerate(mission["stages"][0]["members"], 1):
            self.core.finish(member["task_id"], str(index))
        mission = self.hive.step(mission["id"])
        self.assertEqual(mission["reframes"], [{"ant": "SVE-ARCHITECT-1", "stage": "fanout", "items": ["ask for a falsifier first"]}])

    def test_instance_model_is_seeded_random_from_the_class_pool(self):
        mission = self.hive.step(self.hive.create(self.spec())["id"])
        packets = {e[2]["packet"]["id"]: e[2]["packet"] for e in self.core.events if e[1] == "/v1/tfw/create"}
        for member in mission["stages"][0]["members"]:
            hive = packets[member["task_id"]]["payload"]["hive"]
            self.assertIn(hive["model"], hive["model_pool"])
            self.assertEqual(hive["model_seed"], mission["created"] + "|" + member["ant"])
            import random
            self.assertEqual(random.Random(hive["model_seed"]).choice(hive["model_pool"]), hive["model"])

    def test_wasm_ants_carry_module_and_no_model(self):
        spec = self.spec()
        spec["stages"][0]["ants"] = [{"class": "ant", "count": "auto", "objective": "Run the module", "attempt_key": "calibration:compute",
                                      "wasm": {"module_sha256": "a" * 64, "input": {"x": 1}}}]
        mission = self.hive.step(self.hive.create(spec)["id"])
        packets = [e[2]["packet"] for e in self.core.events if e[1] == "/v1/tfw/create"]
        self.assertEqual([m["ant"] for m in mission["stages"][0]["members"]], [f"SVE-ANT-{i}" for i in range(1, 5)])
        self.assertTrue(all(x["role"] == "anthill" and x["payload"]["wasm_policy"] == self.cfg["wasm"] and "model" not in x["payload"]["hive"] for x in packets))
        self.assertEqual(mission["ant_slots"], 5)  # 4 wasm ants, no tails, 1 verifier
        for index, member in enumerate(mission["stages"][0]["members"], 1):
            self.core.finish(member["task_id"], str(index))
        mission = self.hive.step(mission["id"])
        self.assertEqual((mission["current_stage"], mission["stages"][0]["tails"]), (1, []))
        del spec["stages"][0]["ants"][0]["wasm"]
        with self.assertRaises(ConfigError):
            self.hive.create(spec)

    def test_pinned_map_ants_feed_a_gathering_reduce_ant(self):
        spec = self.spec()
        sons = [{"class": "ant", "objective": f"Learn part {i}", "attempt_key": f"lexicon:son-{i}",
                 "wasm": {"module_sha256": "a" * 64, "input": {"part": i}, "house": house}} for i, house in ((0, "contabo-1"), (1, "contabo-2"))]
        spec["stages"] = [{"id": "sons", "ants": sons},
                          {"id": "merge", "ants": [{"class": "ant", "objective": "Merge", "attempt_key": "lexicon:merge", "wasm": {"module_sha256": "a" * 64, "input": {"op": "merge"}, "gather": "sons"}}]},
                          spec["stages"][1]]
        mission = self.hive.step(self.hive.create(spec)["id"])
        packets = [e[2]["packet"] for e in self.core.events if e[1] == "/v1/tfw/create"]
        self.assertEqual([x["role"] for x in packets], ["anthill@contabo-1", "anthill@contabo-2"])
        self.assertTrue(all(set(x["payload"]["wasm"]) == {"module_sha256", "input"} for x in packets))
        for i, member in enumerate(mission["stages"][0]["members"]):
            self.core.finish_wasm(member["task_id"], {"part": i})
        mission = self.hive.step(self.hive.step(mission["id"])["id"])
        merge = [e[2]["packet"] for e in self.core.events if e[1] == "/v1/tfw/create"][-1]
        self.assertEqual((merge["role"], merge["payload"]["wasm"]["input"]), ("anthill", {"op": "merge", "gathered": [{"part": 0}, {"part": 1}]}))
        self.assertEqual([x.get("declared_house") for x in merge["payload"]["hive"]["upstream_results"]], ["contabo-1", "contabo-2"])
        self.core.artifacts[digest({"part": 1})] = {"part": 9}  # a house lying about its sealed output
        with self.assertRaises(ConfigError):
            self.hive._output(mission["stages"][0]["members"][1])
        for bad in ({"gather": "merge"}, {"gather": "verify"}, {"house": "../x"}):
            broken = json.loads(json.dumps(spec))
            broken["stages"][1]["ants"][0]["wasm"].update(bad)
            with self.assertRaises(ConfigError):
                self.hive.create(broken)

    def test_optional_findings_inventory_is_kept_and_bounded(self):
        from sve_runtime.hive import validate_protocol
        base = {k: "x" if k in {"conclusion", "blind_spots_request"} else ["y"] for k in ("conclusion", "verification_steps", "checks_run", "unchecked", "uncertainty", "counterexamples", "blind_spots_request", "task_reframe")}
        self.assertEqual(validate_protocol({**base, "findings": ["idea | anchor | test"]})["findings"], ["idea | anchor | test"])
        self.assertNotIn("findings", validate_protocol(base))
        with self.assertRaises(ConfigError):
            validate_protocol({**base, "findings": ["z"] * 41})

    def test_quorum_lets_a_stage_survive_one_failed_ant(self):
        spec = self.spec()
        spec["stages"][0]["quorum"] = 1
        mission = self.hive.step(self.hive.create(spec)["id"])
        good, bad = mission["stages"][0]["members"]
        self.core.finish(good["task_id"], "1"); self.core.finish(bad["task_id"], "2", status="quarantined")
        self.core.artifacts["2" * 64] = {"message": "quarantined"}
        mission = self.hive.step(self.hive.step(mission["id"])["id"])  # successor queued and submitted
        self.core.finish(mission["stages"][0]["members"][-1]["task_id"], "3", status="quarantined")
        mission = self.hive.step(mission["id"])
        self.assertEqual((mission["status"], mission["current_stage"]), ("active", 1))  # quorum of one sound reader: no tails, stage advances
        self.assertTrue(any(c["claim_type"] == "negative_result" and "hive-task:" + bad["task_id"] in c["tags"] for c in self.core.claims))
        spec["stages"][0]["quorum"] = 3
        with self.assertRaises(ConfigError):
            self.hive.create(spec)

    def test_failed_tail_hands_over_to_a_successor_tail(self):
        mission = self.hive.step(self.hive.create(self.spec())["id"])
        for member in mission["stages"][0]["members"]:
            self.core.finish(member["task_id"], "1")
        mission = self.hive.step(mission["id"])  # seal first passes, submit tails
        first, second = mission["stages"][0]["tails"]
        self.core.finish(first["task_id"], "4", status="quarantined"); self.core.finish(second["task_id"], "5")
        self.core.artifacts["4" * 64] = {"proposal": ""}
        mission = self.hive.step(mission["id"])
        self.assertEqual((mission["stages"][0]["status"], mission["stages"][0]["tails"][-1]["ant"]), ("tails_pending", first["ant"] + "-R"))
        mission = self.hive.step(mission["id"])
        self.core.finish(mission["stages"][0]["tails"][-1]["task_id"], "6")
        self.assertEqual(self.hive.step(mission["id"])["current_stage"], 1)

    def test_wide_screening_stage_can_skip_tails(self):
        spec = self.spec()
        spec["stages"][0]["tails"] = False
        mission = self.hive.create(spec)
        self.assertEqual(mission["ant_slots"], 3)  # 2 screeners + 1 verifier, no tails
        mission = self.hive.step(mission["id"])
        for member in mission["stages"][0]["members"]:
            self.core.finish(member["task_id"], "1")
        self.assertEqual(self.hive.step(mission["id"])["current_stage"], 1)
        spec["stages"][0]["tails"] = "no"
        with self.assertRaises(ConfigError):
            self.hive.create(spec)

    def test_each_ant_reads_its_own_food(self):
        spec = self.spec()
        spec["food_refs"] = ["c" * 64]
        spec["stages"][0]["ants"][0]["food_refs"] = ["d" * 64]
        self.hive.step(self.hive.create(spec)["id"])
        food = {e[2]["packet"]["role"]: e[2]["packet"]["payload"]["food_refs"] for e in self.core.events if e[1] == "/v1/tfw/create"}
        self.assertEqual((food["architect"], food["historian"]), (["d" * 64], ["c" * 64]))
        spec["stages"][0]["ants"][0]["food_refs"] = ["bad"]
        with self.assertRaises(ConfigError):
            self.hive.create(spec)

    def test_cost_ladder_subscription_then_free_then_paid(self):
        from sve_runtime.config import eligible
        pool = self.cfg["roles"]["architect"]["models"]
        for alias in pool:
            self.cfg["providers"][self.cfg["models"][alias]["provider"]]["enabled"] = True
        self.cfg["models"][pool[-1]]["billing"] = "free"
        self.assertEqual(eligible(self.cfg, "architect", data_class="external")[0], pool[-1])  # free before paid, whatever the config order
        spec = self.spec(); spec["data_class"] = "external"
        self.hive.step(self.hive.create(spec)["id"])
        hive = next(e[2]["packet"]["payload"]["hive"] for e in self.core.events if e[1] == "/v1/tfw/create" and e[2]["packet"]["role"] == "architect")
        self.assertEqual(hive["model"], pool[-1])

    def test_father_assigns_models_to_one_ant(self):
        pool = self.cfg["roles"]["architect"]["models"]
        spec = self.spec()
        spec["stages"][0]["ants"][0]["models"] = [pool[-1]]
        self.hive.step(self.hive.create(spec)["id"])
        hive = next(e[2]["packet"]["payload"]["hive"] for e in self.core.events if e[1] == "/v1/tfw/create" and e[2]["packet"]["role"] == "architect")
        self.assertEqual(hive["model"], pool[-1])
        spec["stages"][0]["ants"][0]["models"] = ["not-a-role-model"]
        with self.assertRaises(ConfigError):
            self.hive.create(spec)

    def test_assigned_unavailable_model_fails_instead_of_falling_back(self):
        pool = self.cfg["roles"]["architect"]["models"]
        spec = self.spec()
        spec["stages"][0]["ants"][0]["models"] = [pool[0]]
        with self.assertRaisesRegex(ConfigError, "Assigned LLM models are unavailable"):
            self.hive.step(self.hive.create(spec)["id"])

        recovery = self.recovery_spec()
        ant = recovery["stages"][0]["ants"][0]
        ant["models"] = [pool[0]]
        ant["recovery"]["prior_provider_family"] = self.cfg["models"][pool[0]]["family"]
        with self.assertRaisesRegex(ConfigError, "Assigned LLM models are unavailable"):
            self.hive.step(self.hive.create(recovery)["id"])
        with self.hive.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM recovery_runs").fetchone()[0], 0)

    def test_subscription_models_are_picked_first(self):
        pool = self.cfg["roles"]["architect"]["models"]
        self.cfg["models"][pool[-1]]["billing"] = "subscription"
        self.hive.step(self.hive.create(self.spec())["id"])
        hive = next(e[2]["packet"]["payload"]["hive"] for e in self.core.events if e[1] == "/v1/tfw/create" and e[2]["packet"]["role"] == "architect")
        self.assertEqual(hive["model"], pool[-1])

    def test_mission_budget_is_shared_by_every_ant_and_tail(self):
        mission = self.hive.create(self.spec())
        mission = self.hive.step(mission["id"])
        packets = [e[2]["packet"] for e in self.core.events if e[1] == "/v1/tfw/create"]
        slots = mission["ant_slots"]
        self.assertEqual(slots, sum(len(x["members"]) * (2 if len(x["members"]) > 1 else 1) for x in mission["stages"]))
        self.assertTrue(all(x["max_cost_usd"] <= mission["max_cost_usd"] / slots for x in packets))


if __name__ == "__main__":
    unittest.main()
