import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

import yaml

from sve_runtime.config import ConfigError, load
from sve_runtime.hive import Hive


ROOT = Path(__file__).resolve().parent.parent


class ModelRoutingTests(unittest.TestCase):
    def test_final_synthesis_draft_is_two_stage_and_placeholder_cannot_launch(self):
        cfg = load(ROOT / "config/colony.yaml")
        raw = (ROOT / "examples/hive/phase_v011_final_synthesis.yaml").read_text()
        spec = yaml.safe_load(raw)
        self.assertEqual(spec["name"], "phase-v011-final-synthesis-r3c")
        self.assertEqual([len(stage["ants"]) for stage in spec["stages"]], [4, 2])
        self.assertEqual([stage["quorum"] for stage in spec["stages"]], [4, 2])
        keys = [ant["attempt_key"] for stage in spec["stages"] for ant in stage["ants"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 6)
        self.assertTrue(all(key.startswith("phase-v011-r3c:") for key in keys))
        self.assertEqual(
            {cfg["models"][ant["models"][0]]["family"] for ant in spec["stages"][0]["ants"]},
            {"deepseek", "moonshot", "z-ai", "qwen"},
        )
        self.assertEqual(
            {cfg["models"][ant["models"][0]]["family"] for ant in spec["stages"][1]["ants"]},
            {"openai", "google"},
        )
        members = [ant for stage in spec["stages"] for ant in stage["ants"]]
        self.assertTrue(all(ant["food_refs"] == ["FINAL_RECOVERY_CAS"] for ant in members))
        self.assertTrue(all("summary and audit first" in ant["objective"] for ant in members))
        self.assertTrue(all("invalid_for_integral_synthesis" in ant["objective"] for ant in members))
        self.assertIn("b0955fe6cef0c500f0234d74947630e53df4041e16cc0cc49e27962798cb43df", raw)
        with tempfile.TemporaryDirectory() as directory:
            cfg["deployment"]["state_dir"] = directory
            with self.assertRaisesRegex(ConfigError, "food_refs"):
                Hive(cfg, ROOT).build(spec)

    def test_h8_recovery_is_bounded_and_placeholder_cannot_launch(self):
        cfg = load(ROOT / "config/colony.yaml")
        raw = (ROOT / "examples/hive/phase_v011_h8_recovery_synthesis.yaml").read_text()
        self.assertNotIn("RECOVERY_CAS", raw)
        spec = yaml.safe_load(raw)
        self.assertEqual(spec["name"], "phase-v011-h8-recovery-synthesis")
        self.assertEqual([len(stage["ants"]) for stage in spec["stages"]], [1, 4, 2])
        self.assertEqual([stage["quorum"] for stage in spec["stages"]], [1, 4, 2])
        keys = [ant["attempt_key"] for stage in spec["stages"] for ant in stage["ants"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 7)
        h8 = spec["stages"][0]["ants"][0]
        self.assertEqual(h8["attempt_key"], "phase-v011-r3:h8:exponent-interval-carrier")
        self.assertTrue(all(key.startswith("phase-v011-r3b:") for key in keys[1:]))
        self.assertEqual(h8["models"], ["router-glm-flash"])
        self.assertEqual(len(h8["objective"].encode()), 967)
        self.assertEqual(h8["recovery"]["objective_sha256"], "92d4b8f986f435f00afd7ba3211b438548d8e6a27b964195a0f5bdeeb02477a2")
        self.assertEqual(h8["recovery"]["prior_artifact_sha256"], "b1b4509e00ddc06ff062ebabbd40b3409afa3e45a997e3e3f1980f6d3f41234e")
        self.assertEqual((h8["recovery"]["max_model_substitutions"], h8["recovery"]["max_transport_retries"]), (1, 1))
        self.assertNotEqual(cfg["models"]["router-glm-flash"]["family"], "moonshot")
        self.assertEqual(
            {cfg["models"][ant["models"][0]]["family"] for ant in spec["stages"][1]["ants"]},
            {"deepseek", "moonshot", "z-ai", "qwen"},
        )
        provenance = spec["objective"] + "\n" + "\n".join(spec["constraints"]) + "\n" + spec["stages"][0]["ants"][0]["objective"]
        self.assertIn("b1b4509e00ddc06ff062ebabbd40b3409afa3e45a997e3e3f1980f6d3f41234e", provenance)
        self.assertIn("instruction-delivery failure", provenance)
        self.assertIn("not a hypothesis result", provenance)
        downstream = [ant for stage in spec["stages"][1:] for ant in stage["ants"]]
        recovery = "b916728304af3e9ebac57edbba83331855955d5eb25619406046b75784296816"
        self.assertTrue(all(ant["food_refs"] == [recovery] for ant in downstream))
        with tempfile.TemporaryDirectory() as directory:
            cfg["deployment"]["state_dir"] = directory
            mission = Hive(cfg, ROOT).build(spec)
            self.assertEqual([len(stage["members"]) for stage in mission["stages"]], [1, 4, 2])
            placeholder = copy.deepcopy(spec)
            placeholder["stages"][1]["ants"][0]["food_refs"] = ["RECOVERY_CAS"]
            with self.assertRaisesRegex(ConfigError, "food_refs"):
                Hive(cfg, ROOT).build(placeholder)

    def test_deployed_r2_spec_is_preserved_while_r3_is_the_launch_candidate(self):
        archived_path = ROOT / "examples/hive/phase_v011_nine_hypotheses_r2.yaml"
        current_path = ROOT / "examples/hive/phase_v011_nine_hypotheses.yaml"
        archived_bytes = archived_path.read_bytes()
        current_bytes = current_path.read_bytes()
        self.assertEqual(
            hashlib.sha256(archived_bytes).hexdigest(),
            "8c5f4982a2bccd0e558f8c7c5ebe4c4cf9b08680ebd53a01b4dc64f55a8360b6",
        )
        self.assertNotEqual(archived_bytes, current_bytes)
        archived = yaml.safe_load(archived_bytes)
        current = yaml.safe_load(current_bytes)
        self.assertEqual(archived["name"], "phase-v011-nine-hypotheses-r2")
        self.assertEqual(current["name"], "phase-v011-nine-hypotheses-r3")
        self.assertEqual(
            archived["food_refs"],
            ["f817038d7ec4ba8857833caee0d96ef3bbd42b23d02a02745c82ba6bbcea818f"],
        )
        for revision, spec in (("r2", archived), ("r3", current)):
            keys = [ant["attempt_key"] for stage in spec["stages"] for ant in stage["ants"]]
            self.assertEqual(len(keys), len(set(keys)))
            self.assertEqual(len(keys), 15)
            self.assertTrue(all(key.startswith(f"phase-v011-{revision}:") for key in keys))

    def test_openrouter_research_aliases_are_typed_and_priced(self):
        cfg = load(ROOT / "config/colony.yaml")
        expected = {
            "router-qwen-max": ("qwen/qwen3.8-max-0902", "qwen", 2, 6, 1_000_000),
            "router-kimi-long": ("moonshotai/kimi-k3", "moonshot", .73, 13.5, 1_048_576),
            "router-glm-flash": ("z-ai/glm-5.3-flash", "z-ai", .0261, .9, 1_048_576),
            "router-deepseek-pro": ("deepseek/deepseek-v4-pro-0813", "deepseek", .66, 1.98, 1_048_576),
            "router-code": ("qwen/qwen3-coder-next", "qwen", .12, .8, 262_144),
        }
        for alias, values in expected.items():
            model = cfg["models"][alias]
            self.assertEqual(model["provider"], "openrouter")
            self.assertEqual(model["data_class"], "external")
            self.assertEqual(model.get("billing", "api"), "api")
            self.assertEqual((model["model"], model["family"], model["input_usd_per_million"],
                              model["output_usd_per_million"], model["context_tokens"]), values)

    def test_nine_hypothesis_template_is_bounded_and_diverse(self):
        cfg = load(ROOT / "config/colony.yaml")
        with tempfile.TemporaryDirectory() as directory:
            cfg["deployment"]["state_dir"] = directory
            spec = yaml.safe_load((ROOT / "examples/hive/phase_v011_nine_hypotheses.template.yaml").read_text())
            mission = Hive(cfg, ROOT).build(spec)
        width, synthesis, verify = mission["stages"]
        self.assertEqual((len(width["members"]), width["quorum"], width["socratic"]), (9, 9, False))
        self.assertEqual((len(synthesis["members"]), synthesis["quorum"], synthesis["socratic"]), (4, 4, False))
        self.assertEqual((len(verify["members"]), verify["quorum"], verify["socratic"]), (2, 2, False))
        aliases = [member["models"][0] for member in width["members"]]
        self.assertGreaterEqual(len({cfg["models"][alias]["family"] for alias in aliases}), 4)
        synthesis_aliases = [member["models"][0] for member in synthesis["members"]]
        self.assertEqual(len({cfg["models"][alias]["family"] for alias in synthesis_aliases}), 4)
        self.assertEqual(mission["max_cost_usd"] / mission["ant_slots"], 1.6)

    def test_actual_nine_hypothesis_mission_requires_food_and_preserves_routes(self):
        cfg = load(ROOT / "config/colony.yaml")
        spec = yaml.safe_load((ROOT / "examples/hive/phase_v011_nine_hypotheses.yaml").read_text())
        with tempfile.TemporaryDirectory() as directory:
            cfg["deployment"]["state_dir"] = directory
            hive = Hive(cfg, ROOT)
            mission = hive.build(spec)
            self.assertEqual(mission["name"], "phase-v011-nine-hypotheses-r3")
            self.assertTrue(all(isinstance(value, str) for value in mission["constraints"]))
            summary = "295bdb47b08523c8f1b19e39d218e15c653233a0af5970def12eb815e395de0f"
            self.assertEqual(mission["food_refs"], [summary])
            constraints = "\n".join(mission["constraints"])
            self.assertIn("f817038d7ec4ba8857833caee0d96ef3bbd42b23d02a02745c82ba6bbcea818f", constraints)
            self.assertIn("a818ce7f-5695-4e4d-8fdb-c390c2a9d7ce", constraints)
            self.assertIn("1.1906057157", constraints)
            sentinel = copy.deepcopy(spec)
            sentinel["food_refs"] = ["__HYPOTHESIS_HYBRID_SHA256__"]
            with self.assertRaisesRegex(ConfigError, "food_refs"):
                hive.build(sentinel)
            missing = copy.deepcopy(spec)
            missing.pop("food_refs")
            with self.assertRaisesRegex(ConfigError, "requires global food_refs"):
                hive.build(missing)
            mission = hive.create(spec)
        self.assertEqual([len(x["members"]) for x in mission["stages"]], [9, 4, 2])
        attempt_keys = [x["attempt_key"] for stage in mission["stages"] for x in stage["members"]]
        self.assertEqual(len(attempt_keys), len(set(attempt_keys)))
        self.assertEqual(len(attempt_keys), 15)
        self.assertTrue(all(x.startswith("phase-v011-r3:") for x in attempt_keys))
        self.assertEqual(mission["max_cost_usd"], 24)
        self.assertTrue(mission["require_food_refs"])
        self.assertTrue(all(not x["socratic"] for x in mission["stages"]))
        self.assertTrue(all("food_refs" not in x for x in mission["stages"][0]["members"]))
        self.assertEqual(
            {tuple(x["food_refs"]) for stage in mission["stages"][1:] for x in stage["members"]},
            {(summary,)},
        )
        self.assertEqual(
            [x["models"][0] for x in mission["stages"][0]["members"]],
            ["router-glm-flash", "router-kimi-long", "router-deepseek-pro", "router-kimi-long",
             "router-glm-flash", "deepseek-pro", "router-qwen-max", "router-kimi-long", "router-code"],
        )
        self.assertEqual(
            {cfg["models"][x["models"][0]]["family"] for x in mission["stages"][0]["members"]},
            {"z-ai", "moonshot", "deepseek", "qwen"},
        )
        self.assertEqual(
            {cfg["models"][x["models"][0]]["family"] for x in mission["stages"][1]["members"]},
            {"deepseek", "moonshot", "z-ai", "qwen"},
        )


if __name__ == "__main__":
    unittest.main()
