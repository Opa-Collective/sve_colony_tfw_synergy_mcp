"""Task-scoped ant workgraphs with durable local orchestration."""
import copy
import datetime as dt
import hashlib
import json
import os
import random
import re
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

import yaml

from .config import TIERS, ConfigError, UniqueLoader, eligible, reachable
from .http import request


PROTOCOL = {
    "required": ["conclusion", "verification_steps", "checks_run", "unchecked", "uncertainty", "counterexamples", "blind_spots_request", "task_reframe"],
    "rule": "Return one concise JSON object. List only checks actually run; put all remaining checks in unchecked. Ask peers what relevant issue you missed. In task_reframe say how the objective itself could be posed better and which tools, decisions or approaches nobody considered (empty list if none). "
            "Hard limits: conclusion and blind_spots_request at most 4000 characters each; every list at most 20 items of at most 2000 characters. "
            "Optional findings: up to 40 evidence-anchored items (at most 2000 characters each) when the task asks for an inventory. "
            "If hive.predecessor is present, continue from its raw output and do not repeat its error.",
}
TERMINAL = {"completed", "quarantined", "needs_human", "cancelled"}
SOCRATES = ("Socrates+: compare the mission's prior assumptions with every sealed new result. Preserve each reproducible useful mechanism even when "
            "its parent claim fails. Return at most 5 evidence-driven items: what nobody considered, which mechanisms combine, which classical assumption "
            "leaked into a new paradigm, and which failure teaches most. Each finding must be: NEW EVIDENCE || claim changed || retained tool or synergy || "
            "child hypothesis with pre-registered metric/guard || cheapest decisive check. Never rewrite an old threshold after seeing results; create a child ID. "
            "No repetition, majority vote, or persuasive speculation without a reproducer.")
HOUSE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}"
RECOVERY_FIELDS = {"hypothesis_id", "objective_sha256", "prior_artifact_sha256", "prior_provider_family",
                   "max_transport_retries", "max_model_substitutions", "required_content_sections"}


def objective_digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def validate_protocol(value, *, tail=False, recovery=None):
    required = set(PROTOCOL["required"])
    if tail:
        required |= {"missed", "contradictions", "additional_checks"}
    if not isinstance(value, dict) or not required <= set(value):
        raise ConfigError("Hive ant protocol fields are missing")
    for key in ("conclusion", "blind_spots_request"):
        if not isinstance(value[key], str) or not value[key].strip() or len(value[key]) > 4000:
            raise ConfigError("Hive ant protocol requires concise " + key)
    for key in required - {"conclusion", "blind_spots_request"}:
        items = value[key]
        if not isinstance(items, list) or len(items) > 20 or any(not isinstance(x, str) or not x.strip() or len(x) > 2000 for x in items):
            raise ConfigError("Hive ant protocol requires a concise text list: " + key)
    if not value["verification_steps"]:
        raise ConfigError("Hive ant must give verification_steps")
    findings = value.get("findings", [])
    if not isinstance(findings, list) or len(findings) > 40 or any(not isinstance(x, str) or not x.strip() or len(x) > 2000 for x in findings):
        raise ConfigError("Hive ant findings must be at most 40 concise text items")
    out = {key: copy.deepcopy(value[key]) for key in sorted(required)} | ({"findings": list(findings)} if findings else {})
    if recovery:
        receipt = value.get("content_receipt")
        if not isinstance(receipt, dict) or set(receipt) != {"hypothesis_id", "objective_sha256", "addressed", "unresolved"}:
            raise ConfigError("Recovery requires an exact content_receipt")
        if receipt["hypothesis_id"] != recovery["hypothesis_id"] or receipt["objective_sha256"] != recovery["objective_sha256"]:
            raise ConfigError("Recovery content_receipt identity differs from its launch contract")
        addressed, unresolved = receipt["addressed"], receipt["unresolved"]
        if not isinstance(addressed, list) or not isinstance(unresolved, list) or any(not isinstance(x, str) for x in addressed + unresolved):
            raise ConfigError("Recovery content_receipt coverage must be string lists")
        expected = recovery["required_content_sections"]
        if len(addressed) != len(set(addressed)) or len(unresolved) != len(set(unresolved)) or set(addressed) & set(unresolved) \
                or set(addressed) | set(unresolved) != set(expected):
            raise ConfigError("Recovery content_receipt must partition every required section exactly once")
        out["content_receipt"] = copy.deepcopy(receipt)
    return out


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


class AntRegistry:
    def __init__(self, path, cfg):
        raw = yaml.load(Path(path).read_text(), Loader=UniqueLoader)
        values = raw.get("ant_classes") if isinstance(raw, dict) else None
        if not isinstance(values, dict) or not values:
            raise ConfigError("config/ants.yaml requires nonempty ant_classes")
        self.classes = {}
        for name, value in values.items():
            if not re.fullmatch(r"[a-z][a-z0-9_-]*", str(name)) or not isinstance(value, dict) or not {"role", "runtime", "capabilities", "max_parallel"} <= set(value) <= {"role", "runtime", "capabilities", "max_parallel", "optimal", "pool"}:
                raise ConfigError("Invalid AntClass: " + str(name))
            role = value["role"]
            if role not in cfg["roles"] or value["runtime"] != cfg["roles"][role]["runtime"]:
                raise ConfigError("AntClass role/runtime differs from colony config: " + name)
            capabilities = value["capabilities"]
            if not isinstance(capabilities, list) or not capabilities or any(not isinstance(x, str) or not x.strip() for x in capabilities):
                raise ConfigError("AntClass capabilities must be nonempty text: " + name)
            if type(value["max_parallel"]) is not int or value["max_parallel"] < 1:
                raise ConfigError("AntClass max_parallel must be positive: " + name)
            optimal = value.get("optimal", 1)
            if type(optimal) is not int or not 1 <= optimal <= value["max_parallel"]:
                raise ConfigError("AntClass optimal must be within 1..max_parallel: " + name)
            pool = value.get("pool", [])
            if not isinstance(pool, list) or any(x not in cfg["roles"][role]["models"] for x in pool):
                raise ConfigError("AntClass pool must be a subset of its role models: " + name)
            self.classes[name] = {"name": name, **copy.deepcopy(value), "optimal": optimal, "pool": pool}

    def get(self, name):
        if name not in self.classes:
            raise ConfigError("Unknown AntClass: " + str(name))
        return self.classes[name]


class Hive:
    def __init__(self, cfg, root, *, transport=None, state=None, internal=False):
        self.cfg, self.root, self.transport, self.internal = cfg, Path(root), transport, internal
        self.ants = AntRegistry(self.root / "config/ants.yaml", cfg)
        state = Path(state or cfg["deployment"]["state_dir"])
        state = state if state.is_absolute() else self.root / state
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = state / "hive.sqlite3"
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS missions(id TEXT PRIMARY KEY, snapshot TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS recovery_runs(key TEXT PRIMARY KEY, mission_id TEXT NOT NULL, task_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS mission_events(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, mission_id TEXT NOT NULL,
                    previous TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, body TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS mission_events_by_mission ON mission_events(mission_id,seq);
                CREATE TRIGGER IF NOT EXISTS mission_events_no_update BEFORE UPDATE ON mission_events
                    BEGIN SELECT RAISE(ABORT,'mission journal is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS mission_events_no_delete BEFORE DELETE ON mission_events
                    BEGIN SELECT RAISE(ABORT,'mission journal is immutable'); END;
            """)
        self.path.chmod(0o600)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous=EXTRA")
            yield db
        finally:
            db.close()

    def _call(self, path, body=None, method="GET", *, human=False):
        if self.transport:
            return self.transport(path, body, method, human)
        url = "internal_url" if self.internal else "host_url"
        base = self.cfg["gateway"][url] if path.startswith("/v1/tfw") else self.cfg["colony"][url]
        token = os.environ["COLONY_HUMAN_TOKEN" if human else "COLONY_API_TOKEN"]
        return request(base.rstrip("/") + path, token, body, method=method, timeout=60)

    def _get(self, db, mission_id):
        row = db.execute("SELECT snapshot FROM missions WHERE id=?", (mission_id,)).fetchone()
        if not row:
            raise ConfigError("Unknown hive mission")
        mission = json.loads(row[0])
        events = db.execute("SELECT previous,hash,body FROM mission_events WHERE mission_id=? ORDER BY seq", (mission_id,)).fetchall()
        previous = "0" * 64
        for event in events:
            if event["previous"] != previous or digest(json.loads(event["body"])) != event["hash"]:
                raise ConfigError("Hive mission journal integrity failure")
            previous = event["hash"]
        if not events or json.loads(events[-1]["body"])["snapshot_digest"] != digest(mission):
            raise ConfigError("Hive mission snapshot differs from its journal")
        return mission

    def _save(self, db, mission, kind, detail):
        row = db.execute("SELECT hash FROM mission_events WHERE mission_id=? ORDER BY seq DESC LIMIT 1", (mission["id"],)).fetchone()
        previous = row[0] if row else "0" * 64
        mission["revision"] += 1
        mission["updated"] = stamp()
        event = {"mission_id": mission["id"], "revision": mission["revision"], "time": mission["updated"],
                 "kind": kind, "detail": detail, "previous": previous, "snapshot_digest": digest(mission)}
        db.execute("INSERT INTO mission_events(mission_id,previous,hash,body) VALUES(?,?,?,?)",
                   (mission["id"], previous, digest(event), encoded(event)))
        db.execute("UPDATE missions SET snapshot=? WHERE id=?", (encoded(mission), mission["id"]))

    def _mutate(self, mission_id, kind, detail, change):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            mission = self._get(db, mission_id)
            change(mission)
            self._save(db, mission, kind, detail)
            db.commit()
            return mission

    def build(self, spec, source=None):
        """Validated mission snapshot, not yet persisted."""
        if not isinstance(spec, dict) or set(spec) - {"name", "objective", "owner", "data_class", "complexity", "risk", "priority", "max_cost_usd", "constraints", "stages", "schedule", "food_refs", "require_food_refs"}:
            raise ConfigError("Invalid hive mission fields")
        for key in ("name", "objective"):
            if not isinstance(spec.get(key), str) or not spec[key].strip():
                raise ConfigError("Hive mission " + key + " must be nonempty")
        constraints = spec.get("constraints", [])
        if not isinstance(constraints, list) or any(not isinstance(x, str) or not x.strip() for x in constraints):
            raise ConfigError("Hive mission constraints must be a list of nonempty strings")
        stages = spec.get("stages")
        if not isinstance(stages, list) or not stages:
            raise ConfigError("Hive mission requires stages")
        seen, built, instances = set(), [], {}
        for stage_index, stage in enumerate(stages):
            if not isinstance(stage, dict) or not {"id", "ants"} <= set(stage) <= {"id", "ants", "tails", "quorum"} or stage.get("tails", True) not in {True, False} \
                    or not re.fullmatch(r"[a-z][a-z0-9_-]*", str(stage["id"])) or stage["id"] in seen:
                raise ConfigError("Invalid or duplicate hive stage")
            seen.add(stage["id"])
            ants = stage["ants"]
            if not isinstance(ants, list) or not ants:
                raise ConfigError("Hive stage requires ants")
            counts, members = {}, []
            for ant in ants:
                if not isinstance(ant, dict) or set(ant) - {"class", "objective", "attempt_key", "repeat_rationale", "memory_outcome", "count", "wasm", "food_refs", "models", "recovery"}:
                    raise ConfigError("Invalid hive ant fields")
                ant_class = self.ants.get(ant.get("class"))
                wasm = ant.get("wasm")
                if (ant_class["runtime"] == "wasm") != (wasm is not None) or (wasm is not None and (
                        not isinstance(wasm, dict) or not {"module_sha256", "input"} <= set(wasm) <= {"module_sha256", "input", "house", "gather"}
                        or not re.fullmatch(r"[0-9a-f]{64}", str(wasm["module_sha256"])) or len(encoded(wasm["input"]).encode()) > self.cfg["wasm"]["max_input_bytes"]
                        or ("house" in wasm and not re.fullmatch(HOUSE, str(wasm["house"])))
                        or ("gather" in wasm and (wasm["gather"] not in seen - {stage["id"]} or not isinstance(wasm["input"], dict) or "gathered" in wasm["input"])))):
                    raise ConfigError("Wasm AntClass needs wasm: {module_sha256, input[, house, gather: <earlier stage>]}; other classes none")
                count = {"auto": ant_class["optimal"], "max": ant_class["max_parallel"]}.get(ant.get("count", 1), ant.get("count", 1))
                if type(count) is not int or count < 1:
                    raise ConfigError("Hive ant count must be a positive integer, auto or max")
                counts[ant_class["name"]] = counts.get(ant_class["name"], 0) + count
                if counts[ant_class["name"]] > ant_class["max_parallel"]:
                    raise ConfigError("Stage exceeds AntClass max_parallel: " + ant_class["name"])
                if not isinstance(ant.get("objective"), str) or not ant["objective"].strip() or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:._/-]{2,127}", str(ant.get("attempt_key", ""))):
                    raise ConfigError("Hive ant needs objective and stable attempt_key")
                refs = ant.get("food_refs", [])
                if not isinstance(refs, list) or len(refs) > 64 or len(set(refs)) != len(refs) or any(not re.fullmatch(r"[0-9a-f]{64}", str(x)) for x in refs) or (refs and ant_class["runtime"] == "wasm"):
                    raise ConfigError("Ant food_refs must be up to 64 distinct material hashes (LLM/Hermes ants only)")
                if "models" in ant and (ant_class["runtime"] == "wasm" or not isinstance(ant["models"], list) or not ant["models"]
                                        or any(x not in self.cfg["roles"][ant_class["role"]]["models"] for x in ant["models"])):
                    raise ConfigError("Ant models must be a nonempty subset of its role models (LLM/Hermes ants only)")
                recovery = ant.get("recovery")
                if recovery is not None:
                    valid = isinstance(recovery, dict) and set(recovery) == RECOVERY_FIELDS \
                        and re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", str(recovery.get("hypothesis_id", ""))) \
                        and re.fullmatch(r"[0-9a-f]{64}", str(recovery.get("objective_sha256", ""))) \
                        and re.fullmatch(r"[0-9a-f]{64}", str(recovery.get("prior_artifact_sha256", ""))) \
                        and isinstance(recovery.get("prior_provider_family"), str) and recovery["prior_provider_family"].strip() \
                        and type(recovery.get("max_transport_retries")) is int and recovery["max_transport_retries"] in {0, 1} \
                        and type(recovery.get("max_model_substitutions")) is int and recovery["max_model_substitutions"] in {0, 1} \
                        and isinstance(recovery.get("required_content_sections"), list) and recovery["required_content_sections"] \
                        and len(recovery["required_content_sections"]) == len(set(recovery["required_content_sections"])) \
                        and all(isinstance(x, str) and x.strip() for x in recovery["required_content_sections"])
                    if not valid or ant_class["runtime"] == "wasm" or len(ant.get("models", [])) != 1:
                        raise ConfigError("Recovery requires exact typed metadata and one pinned LLM model")
                    if recovery["objective_sha256"] != objective_digest(ant["objective"]):
                        raise ConfigError("Recovery objective_sha256 differs from the exact objective bytes")
                    family = self.cfg["models"][ant["models"][0]]["family"]
                    substitutions = int(family != recovery["prior_provider_family"])
                    if substitutions > recovery["max_model_substitutions"]:
                        raise ConfigError("Recovery exceeds its model-family substitution bound")
                outcome = ant.get("memory_outcome", "experiment")
                if outcome not in {"experiment", "negative_result"}:
                    raise ConfigError("memory_outcome must be experiment|negative_result")
                for _ in range(count):
                    instances[ant_class["name"]] = instances.get(ant_class["name"], 0) + 1
                    members.append({**{k: copy.deepcopy(v) for k, v in ant.items() if k != "count"}, "memory_outcome": outcome, "index": len(members),
                                    "ant": f"SVE-{ant_class['name'].upper()}-{instances[ant_class['name']]}",
                                    "task_id": str(uuid.uuid4()), "trace_id": None, "claim_id": None, "result": None})
            quorum = stage.get("quorum", len(members))
            if type(quorum) is not int or not 1 <= quorum <= len(members):
                raise ConfigError("Stage quorum must be 1..number of ants")
            built.append({"id": stage["id"], "index": stage_index, "status": "pending", "members": members, "tails": [], "socratic": stage.get("tails", True), "quorum": quorum})
        if len(built) < 2 or not any(self.ants.get(x["class"])["role"] == "verifier" for x in built[-1]["members"]):
            raise ConfigError("Final hive stage requires a separate verifier AntClass")
        schedule = spec.get("schedule")
        if schedule is not None and (not isinstance(schedule, dict) or set(schedule) != {"interval_hours", "candidate_only"} or type(schedule["interval_hours"]) is not int or schedule["interval_hours"] < 1 or schedule["candidate_only"] is not True):
            raise ConfigError("Scheduled hive missions must be positive-hour candidate_only jobs")
        now = stamp()
        mission = {"id": str(uuid.uuid4()), "name": spec["name"], "objective": spec["objective"],
                   "owner": spec.get("owner", self.cfg["tfw"]["default_owner"]),
                   "data_class": spec.get("data_class", self.cfg["autonomy"]["default_data_class"]),
                   "complexity": spec.get("complexity", "normal"), "risk": spec.get("risk", "medium"),
                   "priority": int(spec.get("priority", 10)), "max_cost_usd": float(spec.get("max_cost_usd", self.cfg["budgets"]["default_task_usd"])),
                   "constraints": list(constraints), "schedule": copy.deepcopy(schedule),
                   "ant_slots": sum(len(x["members"]) + (len(self._thinkers(x)) if len(self._thinkers(x)) > 1 else 0) for x in built),
                   "status": "active", "current_stage": 0, "stages": built, "reframes": [], "revision": -1, "created": now, "updated": now}
        if mission["data_class"] not in {"private", "external"} or mission["complexity"] not in {"trivial", "low", "normal", "high", "extreme"} or mission["risk"] not in {"low", "medium", "high", "critical"}:
            raise ConfigError("Invalid hive data_class/complexity/risk")
        refs = spec.get("food_refs", [])
        if not isinstance(refs, list) or len(refs) > 64 or len(set(refs)) != len(refs) or any(not re.fullmatch(r"[0-9a-f]{64}", str(x)) for x in refs):
            raise ConfigError("food_refs must be up to 64 distinct material envelope hashes")
        require_food_refs = spec.get("require_food_refs", False)
        if type(require_food_refs) is not bool or require_food_refs and not refs:
            raise ConfigError("require_food_refs must be boolean and requires global food_refs")
        mission.update(food_refs=refs, require_food_refs=require_food_refs, source=copy.deepcopy(source), authorized=source is None)
        return mission

    def create(self, spec, source=None):
        mission = self.build(spec, source)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO missions VALUES(?,?)", (mission["id"], encoded(mission)))
            self._save(db, mission, "mission_created", {"name": mission["name"], "stages": len(mission["stages"]), "source": source})
            db.commit()
        return mission

    def get(self, mission_id):
        with self.db() as db:
            return self._get(db, mission_id)

    def by_source(self, issue_id):
        with self.db() as db:
            ids = [row[0] for row in db.execute("SELECT id FROM missions ORDER BY rowid DESC")]
        return next((m for m in (self.get(x) for x in ids) if (m.get("source") or {}).get("paperclip_issue") == issue_id), None)

    def list(self):
        with self.db() as db:
            ids = [row[0] for row in db.execute("SELECT id FROM missions ORDER BY rowid DESC LIMIT 200")]
        return [{k: mission[k] for k in ("id", "name", "status", "current_stage", "revision", "updated")}
                for mission in (self.get(id_) for id_ in ids)]

    def _claims(self, tags):
        query = urlencode({"tags": ",".join(tags), "limit": 100})
        value = self._call("/v1/claims?" + query)
        return value.get("claims", value if isinstance(value, list) else [])

    def _memory(self, attempt_key, data_class):
        claims = self._claims(["hive-attempt:" + attempt_key, "hive-data:" + data_class])
        return [{"id": x["id"], "claim_type": x["claim_type"], "statement": x["statement"],
                 "source_refs": x["source_refs"], "metadata": x.get("metadata", {})} for x in claims]

    def _packet(self, mission, stage, member, *, tail=False):
        ant_class = self.ants.get(member["class"])
        memory = self._memory(member["attempt_key"], mission["data_class"])
        recovery_key = None
        if member.get("recovery") and not member.get("predecessor"):
            recovery_key = "hive-recovery:" + member["recovery"]["hypothesis_id"] + ":" + member["recovery"]["objective_sha256"]
            if self._claims([recovery_key, "hive-data:" + mission["data_class"]]):
                raise ConfigError("Recovery contract already consumed; model-shopping is forbidden: " + recovery_key)
        if any(x["claim_type"] == "negative_result" for x in memory) and not str(member.get("repeat_rationale", "")).strip():
            raise ConfigError("Prior negative attempt requires repeat_rationale: " + member["attempt_key"])
        upstream = []
        for previous in mission["stages"][:stage["index"]]:
            upstream.extend({"task_id": x["task_id"], "ant": x["ant"], "ant_class": x["class"], "artifact": x["result"]["artifact"],
                             "protocol": x["result"]["protocol"], "evidence_status": x["result"].get("evidence_status"),
                             **({"declared_house": x["wasm"]["house"]} if "house" in (x.get("wasm") or {}) else {})}
                            for x in previous["members"] + previous["tails"] if x.get("result"))
        objective_sha = objective_digest(member["objective"])
        payload = {"data_class": mission["data_class"], "allow_task_spawn": False, "hive": {"mission_id": mission["id"],
                   "stage": stage["id"], "ant_class": ant_class, "attempt_key": member["attempt_key"],
                   "objective_sha256": objective_sha,
                   "semantic_memory": memory, "repeat_rationale": member.get("repeat_rationale"),
                   "upstream_results": upstream, "upstream_result_artifacts": [x["artifact"] for x in upstream], "tail": tail}, "ant_protocol": PROTOCOL}
        if member.get("recovery"):
            payload["hive"].update(recovery=copy.deepcopy(member["recovery"]), pinned_model=True)
        families = [x["result"].get("provider_family") for previous in mission["stages"][:stage["index"]]
                    for x in previous["members"] if x.get("result") and x["result"].get("provider_family")]
        if ant_class["role"] == "verifier":
            if not families:
                raise ConfigError("Verifier requires a sealed builder provider family")
            payload["builder_provider_families"] = sorted(set(families))
        role = ant_class["role"]
        if ant_class["runtime"] == "wasm":
            wasm = copy.deepcopy(member["wasm"])
            if "gather" in wasm:
                source = next(x for x in mission["stages"] if x["id"] == wasm.pop("gather"))
                wasm["input"]["gathered"] = [self._output(x) for x in source["members"] if self.ants.get(x["class"])["runtime"] == "wasm"]
                if not wasm["input"]["gathered"] or len(encoded(wasm["input"]).encode()) > self.cfg["wasm"]["max_input_bytes"]:
                    raise ConfigError("Gathered Wasm input is empty or exceeds wasm.max_input_bytes: " + member["ant"])
            if "house" in wasm:
                role += "@" + wasm.pop("house")
            payload.update(wasm=wasm, wasm_policy=copy.deepcopy(self.cfg["wasm"]))
        else:
            food = member.get("food_refs") or mission["food_refs"]  # an ant's own piece of food, else the mission's
            if food:
                payload["food_refs"] = list(food)
            pool = [x for x in eligible(self.cfg, ant_class["role"], data_class=mission["data_class"], builder_family=payload.get("builder_provider_families"),
                                        complexity=mission["complexity"], alive=lambda a: reachable(self.cfg, a)) if not ant_class["pool"] or x in ant_class["pool"]]
            if member.get("models"):  # the Father may assign models to one ant (math-heavy, cheap, long-context, another family)
                pool = [x for x in pool if x in member["models"]]
                if not pool:
                    raise ConfigError("Assigned LLM models are unavailable for " + member["ant"])
            if member.get("predecessor"):  # a successor thinks with another model family than the ant that failed
                pool = [x for x in pool if self.cfg["models"][x]["family"] != member["predecessor"].get("provider_family")] or pool
            if not pool:
                raise ConfigError("Empty LLM pool for " + member["ant"])
            seed = mission["created"] + "|" + member["ant"]
            tier = lambda alias: TIERS[self.cfg["models"][alias].get("billing", "api")]
            cheapest = pool if member.get("models") else [x for x in pool if tier(x) == min(map(tier, pool))]  # an assigned model is the Father's call
            payload["hive"].update(model=random.Random(seed).choice(cheapest), model_seed=seed, model_pool=pool)
        if member.get("predecessor"):
            remains = self._call("/v1/artifacts/" + member["predecessor"]["artifact"])
            payload["hive"]["predecessor"] = {**member["predecessor"], "raw_output": str(remains.get("repair") or remains.get("proposal") or remains.get("message") or "")[-24000:]}
        if tail:
            payload["hive"]["sealed_first_pass"] = member["sealed_first_pass"]
            payload["hive"]["peer_first_passes"] = member["peer_first_passes"]
            payload["ant_protocol"] = {**PROTOCOL, "required": PROTOCOL["required"] + ["missed", "contradictions", "additional_checks"],
                                       "tail_rule": "Compare every sealed peer first pass. Return only evidence-bound omissions, contradictions, and additional checks."}
        if recovery_key:
            local_key = mission["data_class"] + ":" + recovery_key
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT task_id FROM recovery_runs WHERE key=?", (local_key,)).fetchone()
                if row and row["task_id"] != member["task_id"]:
                    raise ConfigError("Recovery contract already consumed; model-shopping is forbidden: " + recovery_key)
                db.execute("INSERT OR IGNORE INTO recovery_runs VALUES(?,?,?)", (local_key, mission["id"], member["task_id"]))
                db.commit()
        return {"id": member["task_id"], "kind": "hive-socratic-tail" if tail else "hive-ant", "role": role,
                "objective": member["objective"], "priority": mission["priority"], "complexity": mission["complexity"],
                "risk": mission["risk"], "max_cost_usd": min(mission["max_cost_usd"] / mission["ant_slots"], self.cfg["roles"][ant_class["role"]]["max_cost_usd"]), "payload": payload}

    def _output(self, member):
        """Sealed Wasm output of an earlier ant, re-checked against the hash its house reported."""
        execution = self._call("/v1/artifacts/" + member["result"]["artifact"])["execution"]
        value = self._call("/v1/artifacts/" + execution["output_sha256"])
        if digest(value) != execution["output_sha256"]:
            raise ConfigError("Gathered output differs from its sealed hash: " + member["ant"])
        return value

    def _plan(self, mission, packet):
        return {"owner": mission["owner"], "value": mission["objective"],
                "constraints": mission["constraints"] or ["Advisory candidate only; no canonical mutation or deployment"],
                "acceptance_criteria": ["Protocol envelope is complete", "Exact result artifact is retained", "Separate human acceptance remains required"],
                "verification_plan": ["Run the returned verification_steps independently", "Inspect checks_run and unchecked against the exact result artifact"],
                "stop_conditions": ["Missing evidence", "Scope expansion", "Failed or unknown required check"],
                "sources": packet["payload"]["hive"]["upstream_result_artifacts"], "alternatives": [],
                "unknowns": ["Agent output is advisory until independently reviewed"]}

    def _submit(self, mission, stage, members, *, tail=False):
        for member in members:
            if member["trace_id"] is None:
                trace = self._call("/v1/tfw/by-task/" + member["task_id"], human=True)["trace"]
                if trace is None:
                    packet = self._packet(mission, stage, member, tail=tail)
                    trace = self._call("/v1/tfw/create", {"plan": self._plan(mission, packet), "packet": packet}, "POST", human=True)
                member["trace_id"] = trace["id"]
                self._mutate(mission["id"], "trace_created", {"stage": stage["id"], "task_id": member["task_id"], "trace_id": trace["id"]},
                             lambda saved, task_id=member["task_id"], trace_id=trace["id"]: self._member(saved, task_id).__setitem__("trace_id", trace_id))
        mission = self.get(mission["id"])
        stage = mission["stages"][mission["current_stage"]]
        members = stage["tails"] if tail else stage["members"]
        for member in members:
            trace = self._call("/v1/tfw/" + member["trace_id"], human=True)
            if not trace["plan_approved"]:
                self._call("/v1/tfw/" + member["trace_id"] + "/approve-plan",
                           {"actor": mission["owner"], "expected_revision": trace["revision"]}, "POST", human=True)
        return self._mutate(mission["id"], "stage_submitted", {"stage": stage["id"], "tail": tail, "count": len(members)},
                            lambda saved: saved["stages"][saved["current_stage"]].update(status="tails_running" if tail else "running"))

    @staticmethod
    def _member(mission, task_id):
        for stage in mission["stages"]:
            for member in stage["members"] + stage["tails"]:
                if member["task_id"] == task_id:
                    return member
        raise ConfigError("Unknown hive task")

    def _seal(self, mission, stage, members):
        tail = members is stage["tails"]
        tasks = [(member, self._call("/v1/tasks/" + member["task_id"])) for member in members]
        if any(task.get("status") not in TERMINAL for _, task in tasks):
            return None
        for member, task in tasks:
            result = task.get("result") or {}
            artifact = result.get("result_artifact_sha256")
            if not isinstance(artifact, str) or not re.fullmatch(r"[0-9a-f]{64}", artifact):
                raise ConfigError("Hive task completed without exact result artifact: " + member["task_id"])
            try:
                protocol = validate_protocol(result.get("ant_protocol"), tail=tail, recovery=member.get("recovery"))
                protocol_error = None
            except ConfigError as error:
                protocol, protocol_error = None, result.get("protocol_error") or result.get("message") or str(error)
            food_access = result.get("food_access")
            unresolved = ((protocol or {}).get("content_receipt") or {}).get("unresolved", [])
            if isinstance(food_access, dict) and food_access.get("budget_exhausted"):
                evidence_status, evidence_reason = "unresolved_budget", "food_budget_exhausted"
            elif task["status"] in {"quarantined", "cancelled"} or result.get("error") or result.get("error_type"):
                evidence_status, evidence_reason = "infrastructure_failure", result.get("message") or task["status"]
            elif protocol_error or unresolved:
                evidence_status, evidence_reason = "invalid_content", protocol_error or "content_receipt has unresolved sections: " + ", ".join(unresolved)
            else:
                evidence_status, evidence_reason = "usable", None
            member["result"] = {"status": task["status"], "artifact": artifact, "model": result.get("model"),
                                "provider_family": result.get("provider_family"), "protocol": protocol,
                                "protocol_error": protocol_error, "evidence_status": evidence_status,
                                "evidence_reason": evidence_reason, "food_access": copy.deepcopy(food_access)}
            existing = self._claims(["hive-task:" + member["task_id"]])
            if existing:
                member["claim_id"] = existing[0]["id"]
                continue
            negative = evidence_status != "unresolved_budget" and (
                member["memory_outcome"] == "negative_result" or evidence_status in {"invalid_content", "infrastructure_failure"})
            recovery_tag = (["hive-recovery:" + member["recovery"]["hypothesis_id"] + ":" + member["recovery"]["objective_sha256"]]
                            if member.get("recovery") else [])
            claim = self._call("/v1/claims", {"claim_type": "negative_result" if negative else "experiment",
                "statement": member["attempt_key"] + ": " + (protocol["conclusion"] if protocol else protocol_error), "source_refs": [artifact],
                "tags": ["hive", "hive-attempt:" + member["attempt_key"], "hive-task:" + member["task_id"], "hive-stage:" + stage["id"], "hive-data:" + mission["data_class"]] + recovery_tag,
                "metadata": {"mission_id": mission["id"], "task_id": member["task_id"], "trace_id": member["trace_id"],
                             "data_class": mission["data_class"], "attempt_key": member["attempt_key"], "objective": member["objective"],
                             "objective_sha256": objective_digest(member["objective"]), "recovery": copy.deepcopy(member.get("recovery")),
                             "outcome": "negative_result" if negative else "experiment", "status": task["status"],
                             "evidence_status": evidence_status, "evidence_reason": evidence_reason, "food_access": copy.deepcopy(food_access),
                             "ant_protocol": protocol, "protocol_error": protocol_error, "result_artifact_sha256": artifact}}, "POST")
            member["claim_id"] = claim["id"]
        def apply(saved):
            for member in members:
                target = self._member(saved, member["task_id"])
                target.update(result=member["result"], claim_id=member["claim_id"])
                if member["result"]["protocol"] and member["result"]["protocol"]["task_reframe"]:
                    saved["reframes"].append({"ant": member["ant"], "stage": stage["id"], "items": member["result"]["protocol"]["task_reframe"]})
        sealed = self._mutate(mission["id"], "tails_sealed" if tail else "first_pass_sealed",
                              {"stage": stage["id"], "artifacts": [x["result"]["artifact"] for x in members]}, apply)
        failed = [x for x in members if x["result"]["evidence_status"] != "usable"]
        relayed = {m["predecessor"]["ant"] for m in members if m.get("predecessor")}
        retry = [x for x in failed if self.ants.get(x["class"])["runtime"] != "wasm" and not x.get("predecessor") and x["ant"] not in relayed
                 and (not x.get("recovery") or x["result"]["evidence_status"] == "infrastructure_failure" and x["recovery"]["max_transport_retries"] == 1)]
        if retry:  # a failed ant hands its remains to one successor; the colony continues with its error in view
            successors = [{**{k: copy.deepcopy(x[k]) for k in x if k in {"class", "objective", "attempt_key", "memory_outcome", "food_refs", "models", "recovery", "sealed_first_pass", "peer_first_passes"}},
                           "repeat_rationale": f"Successor of {x['ant']}, which failed ({x['result']['protocol_error'] or x['result']['status']}); continue from its raw output.",
                           "predecessor": {"ant": x["ant"], "artifact": x["result"]["artifact"], "error": x["result"]["protocol_error"] or x["result"]["status"],
                                           "provider_family": x["result"].get("provider_family")},
                           "index": len(members) + i, "ant": x["ant"] + "-R", "task_id": str(uuid.uuid4()), "trace_id": None, "claim_id": None, "result": None}
                          for i, x in enumerate(retry)]
            def relay(saved):
                saved["stages"][saved["current_stage"]]["tails" if tail else "members"].extend(successors)
                saved["stages"][saved["current_stage"]]["status"] = "tails_pending" if tail else "pending"
            return self._mutate(mission["id"], "successors_created", {"stage": stage["id"], "for": [x["ant"] for x in retry]}, relay)
        recovery_failed = [x for x in failed if x.get("recovery") and not (
            x["result"]["evidence_status"] == "infrastructure_failure" and x["ant"] in relayed)]
        if recovery_failed:
            def block_recovery(saved):
                saved["status"] = "blocked"
                saved["stages"][saved["current_stage"]]["status"] = "blocked"
            return self._mutate(mission["id"], "recovery_blocked",
                                {"stage": stage["id"], "tasks": [x["task_id"] for x in recovery_failed]}, block_recovery)
        if len(members) - len(failed) < min(stage.get("quorum", len(members)), len(members)):  # failed ants stay negative results in memory
            def block(saved):
                saved["status"] = "blocked"
                saved["stages"][saved["current_stage"]]["status"] = "blocked"
            return self._mutate(mission["id"], "stage_blocked", {"stage": stage["id"], "tasks": [x["task_id"] for x in failed]},
                                block)
        return sealed

    def _thinkers(self, stage):
        """Socratic tails are for LLM ants (unless a wide screening stage opts out); Wasm compute is checked by replay instead."""
        return [x for x in stage["members"] if self.ants.get(x["class"])["runtime"] != "wasm"] if stage.get("socratic", True) else []

    def _sound(self, stage):
        return [x for x in self._thinkers(stage) if (x.get("result") or {}).get("protocol") and x["result"].get("evidence_status") == "usable"]

    def _tails(self, mission, stage):
        thinkers = self._sound(stage)
        artifacts = [{"task_id": x["task_id"], "ant_class": x["class"], "artifact": x["result"]["artifact"],
                      "protocol": x["result"]["protocol"]} for x in thinkers]
        tails = []
        for position, member in enumerate(thinkers):
            peers = [x for x in artifacts if x["task_id"] != member["task_id"]]
            tails.append({"class": member["class"], "ant": member["ant"] + "-TAIL", "objective": "I know that I know nothing: inspect sealed peer first passes and your own. Name what any of you missed, contradictions, additional checks, and how the task itself could be posed better.",
                          "attempt_key": "tail:" + mission["id"] + ":" + stage["id"] + ":" + str(member["index"]),
                          "repeat_rationale": None, "memory_outcome": "experiment", "index": member["index"], "task_id": str(uuid.uuid4()),
                          "trace_id": None, "claim_id": None, "result": None, "sealed_first_pass": artifacts[position], "peer_first_passes": peers})
        return self._mutate(mission["id"], "socratic_tails_created", {"stage": stage["id"], "count": len(tails)},
                            lambda saved: saved["stages"][saved["current_stage"]].update(tails=tails, status="tails_pending"))

    def step(self, mission_id):
        mission = self.get(mission_id)
        if mission["status"] != "active":
            return mission
        if not mission.get("authorized", True):
            raise ConfigError("Paperclip mission awaits host verification of the human confirmation")
        stage = mission["stages"][mission["current_stage"]]
        if stage["status"] == "pending":
            return self._submit(mission, stage, stage["members"])
        if stage["status"] == "running":
            sealed = self._seal(mission, stage, stage["members"])
            if sealed is None:
                return mission
            if sealed["status"] == "blocked" or sealed["stages"][sealed["current_stage"]]["status"] == "pending":  # blocked, or successors queued
                return sealed
            mission, stage = sealed, sealed["stages"][sealed["current_stage"]]
            if len(self._sound(stage)) > 1:
                mission = self._tails(mission, stage)
                stage = mission["stages"][mission["current_stage"]]
                return self._submit(mission, stage, stage["tails"], tail=True)
            return self._advance(mission)
        if stage["status"] == "tails_pending":
            return self._submit(mission, stage, stage["tails"], tail=True)
        if stage["status"] == "tails_running":
            sealed = self._seal(mission, stage, stage["tails"])
            return mission if sealed is None else sealed if sealed["status"] == "blocked" or sealed["stages"][sealed["current_stage"]]["status"] == "tails_pending" else self._advance(sealed)
        raise ConfigError("Invalid hive stage state")

    def _advance(self, mission):
        def apply(saved):
            stage = saved["stages"][saved["current_stage"]]
            stage["status"] = "complete"
            if saved["current_stage"] + 1 == len(saved["stages"]):
                saved["status"] = "candidate_ready"
                if saved["schedule"]:
                    saved["next_due"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=saved["schedule"]["interval_hours"])).isoformat()
            else:
                saved["current_stage"] += 1
        return self._mutate(mission["id"], "stage_completed", {"stage": mission["stages"][mission["current_stage"]]["id"]}, apply)


def parse_spec(text):
    """Mission YAML from a document or model reply; a ```yaml fence is optional."""
    fenced = re.search(r"```(?:yaml)?\s*\n(.*?)```", text, re.S)
    value = yaml.load(fenced.group(1) if fenced else text, Loader=UniqueLoader)
    if not isinstance(value, dict):
        raise ConfigError("Hive mission must be a YAML mapping")
    return value


def translator_prompt(ants, cfg):
    classes = {k: {x: v[x] for x in ("role", "runtime", "capabilities", "optimal", "max_parallel")} for k, v in ants.classes.items()}
    return ("You translate a project task into one SVE Hive mission in YAML. Reply with the YAML only. "
            "Fields: name, objective, complexity (trivial|low|normal|high|extreme), risk (low|medium|high|critical), priority, max_cost_usd, constraints (list), "
            "stages (>=2, ordered; each {id, ants: [{class, count (N|auto|max), objective, attempt_key}]}); the last stage must contain a verifier ant. "
            "attempt_key is stable, 3-128 chars [A-Za-z0-9:._/-]. Use only these AntClasses: " + encoded(classes) + ". "
            "Wasm ants (runtime wasm) need wasm: {module_sha256, input} and are only allowed when the task names a module hash; optional house pins one fleet house "
            "and gather: <earlier stage id> passes that stage's Wasm outputs as input.gathered (map-reduce). "
            "Add one socrates ant (objective as given by the colony) next to the final verifier when that class exists. Prefer the fewest ants that can answer the task; split independent sub-questions into parallel ants; keep max_cost_usd <= "
            + str(cfg["budgets"]["default_task_usd"]) + ". If the task is ambiguous, encode the ambiguity as an explicit first-stage question for the ants.")


def read_spec(path):
    value = yaml.load(Path(path).read_text(), Loader=UniqueLoader)
    if not isinstance(value, dict):
        raise ConfigError("Hive mission must be a YAML mapping")
    return value


def brief(mission):
    """Mission view for terminals: inline Wasm inputs are shown by digest."""
    view = copy.deepcopy(mission)
    for member in (m for stage in view["stages"] for m in stage["members"] if m.get("wasm")):
        member["wasm"]["input"] = "sha256:" + digest(member["wasm"]["input"])
    return view


def run(cfg, root, args, *, transport=None):
    if not args or args[0] not in {"create", "status", "step", "list", "upload", "autopilot"}:
        raise ConfigError("hive create FILE.yaml [FOOD_SHA...] | status MISSION_ID | step MISSION_ID | list | upload FILE | autopilot")
    if args == ["autopilot"]:
        from .paperclip import hive_autopilot
        return {"autopilot": hive_autopilot(cfg, root)}
    hive, command = Hive(cfg, root, transport=transport), args[0]
    if command == "upload" and len(args) == 2:
        return hive._call("/v1/artifacts", Path(args[1]).read_bytes(), "POST")
    if command == "list" and len(args) == 1:
        return {"missions": hive.list()}
    if command == "create" and len(args) >= 2:
        spec = read_spec(args[1])
        spec["food_refs"] = spec.get("food_refs", []) + args[2:]
        return brief(hive.create(spec))
    if command in {"status", "step"} and len(args) == 2:
        return brief(hive.get(args[1]) if command == "status" else hive.step(args[1]))
    raise ConfigError("Wrong hive command/argument count")
