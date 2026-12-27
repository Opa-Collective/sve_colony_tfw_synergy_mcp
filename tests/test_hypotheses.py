import io
import math
import shlex
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from scripts.hypotheses import dispatch, issue_command, lineage, verdict


HEADER = "profile n method passes converged residual orth_u orth_v energy max_rel_vs_dgesdd min_rel_vs_dgesdd seconds\n"


def row(
    passes=10,
    residual="1e-14",
    orth_u="1e-14",
    orth_v="1e-14",
    energy="1e-15",
    tail_max="1e-5",
    tail_min="1e-5",
    seconds=1,
    method="four_beat",
):
    return f"p 2 {method} {passes} true {residual} {orth_u} {orth_v} {energy} {tail_max} {tail_min} {seconds}\n"


class HypothesisRatchetTests(unittest.TestCase):
    def test_tail_regression_rejects_primary_metric_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row())
            candidate.write_text(HEADER + row(passes=5, tail_max="8e-5", tail_min="8e-5"))

            result = verdict(baseline, candidate, "passes lower 20%")

            self.assertEqual(result["verdict"], "reject")
            self.assertEqual(result["disposition"], "retain-tool")
            self.assertEqual(result["guard_regressions"], ["p:tail_max", "p:tail_min"])

    def test_orth_v_regression_rejects_primary_metric_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row(orth_v="2e-11"))
            candidate.write_text(HEADER + row(passes=5, orth_v="3e-11"))

            result = verdict(baseline, candidate, "passes lower 20%")

            self.assertEqual(result["verdict"], "reject")
            self.assertIn("p:orth_v", result["guard_regressions"])

    def test_cost_regression_rejects_accuracy_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row(residual="2e-9"))
            candidate.write_text(HEADER + row(passes=11, residual="1e-9", seconds=1.2))

            result = verdict(baseline, candidate, "residual lower 20%")

            self.assertEqual(result["verdict"], "reject")
            self.assertIn("p:passes", result["guard_regressions"])
            self.assertIn("p:seconds", result["guard_regressions"])

    def test_machine_noise_is_equivalent_not_a_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row())
            candidate.write_text(HEADER + row(passes=5, residual="9e-13", orth_v="8e-13"))

            result = verdict(baseline, candidate, "passes lower 20%")

            self.assertEqual(result["verdict"], "accept")
            self.assertEqual(result["guard_regressions"], [])

    def test_profile_mismatch_fails_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row())
            candidate.write_text(HEADER + row().replace("p 2", "q 2"))

            with self.assertRaisesRegex(ValueError, "profile mismatch"):
                verdict(baseline, candidate, "passes lower 20%")

    def test_named_candidate_route_is_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            baseline.write_text(HEADER + row())
            candidate.write_text(HEADER + row(passes=5, method="four_beat_algebra"))

            self.assertEqual(verdict(baseline, candidate, "passes lower 20%")["verdict"], "accept")

    def test_proven_unresolved_tail_is_not_scored_relatively(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            trust = " tail_lower tail_upper tail_resolved\n"
            baseline.write_text((HEADER.rstrip() + trust) + row().rstrip() + " 0 1e-12 false\n")
            candidate.write_text(
                (HEADER.rstrip() + trust)
                + row(passes=5, tail_max="9e-1", tail_min="9e-1").rstrip()
                + " 0 1e-12 false\n"
            )

            self.assertEqual(verdict(baseline, candidate, "passes lower 20%")["verdict"], "accept")

    def test_lost_tail_resolution_is_a_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            trust = " tail_lower tail_upper tail_resolved\n"
            baseline.write_text((HEADER.rstrip() + trust) + row().rstrip() + " 1e-6 2e-6 true\n")
            candidate.write_text((HEADER.rstrip() + trust) + row(passes=5).rstrip() + " 0 2e-6 false\n")

            result = verdict(baseline, candidate, "passes lower 20%")

            self.assertEqual(result["verdict"], "reject")
            self.assertIn("p:tail_resolution", result["guard_regressions"])

    def test_unresolved_tail_cannot_be_primary_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.txt"
            candidate = root / "candidate.txt"
            trust = " tail_lower tail_upper tail_resolved\n"
            baseline.write_text((HEADER.rstrip() + trust) + row(tail_min="1").rstrip() + " 0 1e-12 false\n")
            candidate.write_text((HEADER.rstrip() + trust) + row(tail_min="1e-9").rstrip() + " 0 1e-12 false\n")

            result = verdict(baseline, candidate, "tail lower 20%")

            self.assertEqual(result["verdict"], "reject")
            self.assertEqual(result["gain"], -math.inf)


class HypothesisDispatchTests(unittest.TestCase):
    def args(self, root, **overrides):
        bodies = root / "bodies"
        bodies.mkdir()
        (bodies / "HEAD").write_text("000\n")
        cards = [{"id": "E1", "H": "Try phase-native beats", "metric": "passes lower 20%", "cost": "L", "select": True}]
        hypotheses = root / "hypotheses.yaml"
        hypotheses.write_text(yaml.safe_dump(cards))
        values = {"hypotheses": str(hypotheses), "out_dir": str(root / "out"), "replicas": 1, "ids": None,
                  "replica_roles": None,
                  "large_agents": ["builder-a", "builder-b"], "small_agents": ["small-a"], "bodies": str(bodies),
                  "verifier_agent": None, "paperclip_project": "Phase Algebra Engine"}
        values.update(overrides)
        return SimpleNamespace(**values)

    def run_dispatch(self, args):
        stdout = io.StringIO()
        with patch("sys.stdout", stdout):
            dispatch(args)
        return stdout.getvalue()

    def test_replicas_are_deterministic_round_robin_and_verification_is_deferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = self.args(root, replicas=3, verifier_agent="verifier",
                             replica_roles=["builder", "falsifier", "integration oracle"])
            out = Path(args.out_dir)
            out.mkdir()
            (out / "H-stale.md").write_text("must not influence assignment")

            first = self.run_dispatch(args)
            packs = {p.name: p.read_text() for p in out.glob("E1*.md")}
            second = self.run_dispatch(args)

            self.assertEqual(first, second)
            self.assertEqual(packs, {p.name: p.read_text() for p in out.glob("E1*.md")})
            self.assertEqual(first.count('"builder-a"'), 2)
            self.assertEqual(first.count('"builder-b"'), 1)
            self.assertIn("# DEFER until every replica artifact is collected:", first)
            self.assertIn("do not inspect sibling replicas", packs["E1-r01-of-03.md"])
            self.assertIn("Independent role: falsifier", packs["E1-r02-of-03.md"])
            self.assertNotIn("builder-a", packs["E1-compare.md"])

    def test_single_replica_keeps_the_original_pack_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = self.args(Path(tmp))
            output = self.run_dispatch(args)
            self.assertTrue(Path(args.out_dir, "E1.md").is_file())
            self.assertNotIn("DEFER", output)

    def test_invalid_replica_count_and_duplicate_ids_fail_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "replicas must be positive"):
                self.run_dispatch(self.args(root, replicas=0))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "one nonempty role per replica"):
                self.run_dispatch(self.args(Path(tmp), replicas=2, replica_roles=["builder"]))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = self.args(root)
            cards = yaml.safe_load(Path(args.hypotheses).read_text())
            Path(args.hypotheses).write_text(yaml.safe_dump(cards + cards))
            with self.assertRaisesRegex(ValueError, "unique safe names"):
                self.run_dispatch(args)

    def test_issue_command_keeps_shell_metacharacters_in_one_argument(self):
        command = issue_command("agent", 'title"; touch /tmp/not-run; #', "pack with spaces.md", "project")
        fields = shlex.split(command)
        self.assertEqual(len(fields), 7)
        self.assertEqual(fields[:3], ["./fleet", "cli", "issue"])
        self.assertIn("touch /tmp/not-run", fields[4])


class HypothesisLineageTests(unittest.TestCase):
    def test_retain_preserves_a_nonpromoted_tool_without_moving_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bodies"
            (root / "000/body").mkdir(parents=True)
            (root / "000/body/lib.rs").write_text("frame carry")
            (root / "000/table.txt").write_text(HEADER + row())
            (root / "HEAD").write_text("000\n")
            (root / "LINEAGE.md").write_text("lineage\n")
            candidate = Path(tmp) / "candidate.txt"
            candidate.write_text(HEADER + row(passes=5, tail_min="1", tail_max="1"))
            body = Path(tmp) / "candidate-body"
            body.mkdir()
            (body / "lib.rs").write_text("useful mechanism")
            cards = Path(tmp) / "cards.yaml"
            cards.write_text(yaml.safe_dump([{"id": "E-frame", "metric": "passes lower 20%"}]))
            args = SimpleNamespace(action="retain", root=str(root), body=str(body), table=str(candidate), hypotheses=str(cards),
                                   id="E-frame", report=None, use_when="frame carry applies", limitations="tail is unresolved")

            with patch("sys.stdout", io.StringIO()):
                lineage(args)

            self.assertEqual((root / "HEAD").read_text(), "000\n")
            record = yaml.safe_load((root / "tools/E-frame/TOOL.yaml").read_text())
            self.assertEqual(record["result"]["disposition"], "retain-tool")
            self.assertEqual((root / "tools/E-frame/body/lib.rs").read_text(), "useful mechanism")
            self.assertIn("retain-tool", (root / "LINEAGE.md").read_text())


if __name__ == "__main__":
    unittest.main()
