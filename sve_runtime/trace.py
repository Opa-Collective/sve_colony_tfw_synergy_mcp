"""SVE runtime realization of TFW continuity, bounded delegation and acceptance.

SVE License v6.0. TFW concepts: Sanzhar Aubakirov, MIT;
https://github.com/saubakirov/trace-first-starter. See THIRD_PARTY_NOTICES.md.
SQLite is authoritative here; Markdown is an explicitly read-only export.
This adapter is not the native Git-based TFW Full implementation.
"""
import copy
import datetime as dt
import hashlib
import json
import math
import re
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from .config import ConfigError
from .http import RemoteError, request


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def packet_digest(packet, *, external=False):
    value = {k: copy.deepcopy(packet.get(k)) for k in
             ("kind", "role", "objective", "priority", "complexity", "risk", "max_cost_usd", "payload")}
    value["payload"] = value["payload"] or {}
    if isinstance(value["max_cost_usd"], (int, float)) and not isinstance(value["max_cost_usd"], bool):
        value["max_cost_usd"] = round(float(value["max_cost_usd"]), 9)
    value["payload"].pop("tfw_trace_id", None)
    if external:
        value["payload"].pop("paperclip_run_id", None)
    return digest(value)


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(label + " must be nonempty text")
    return value


def texts(value, label):
    if not isinstance(value, list) or not value or len(value) > 100:
        raise ConfigError(label + " must be a nonempty list (at most 100 items)")
    return [nonempty(x, label) for x in value]


class TraceStore:
    def __init__(self, directory, cfg):
        self.root, self.cfg = Path(directory), cfg
        self.food = None
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / "tfw.sqlite3"
        with self.db() as c:
            c.executescript("""
                -- A separate MCP process reads this file from a read-only
                -- mount, including after the last writer closes its connection.
                PRAGMA journal_mode=DELETE;
                CREATE TABLE IF NOT EXISTS traces(
                    id TEXT PRIMARY KEY, task_id TEXT NOT NULL UNIQUE,
                    external_key TEXT UNIQUE, snapshot TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS plans(digest TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT NOT NULL,
                    previous TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, body TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS events_by_trace ON events(trace_id,seq);
                CREATE TRIGGER IF NOT EXISTS plans_no_update BEFORE UPDATE ON plans
                    BEGIN SELECT RAISE(ABORT,'frozen plan is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS plans_no_delete BEFORE DELETE ON plans
                    BEGIN SELECT RAISE(ABORT,'frozen plan is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
                    BEGIN SELECT RAISE(ABORT,'trace event is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
                    BEGIN SELECT RAISE(ABORT,'trace event is immutable'); END;
            """)
        self.path.chmod(0o600)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            c.execute('PRAGMA synchronous=EXTRA')
            yield c
        finally:
            c.close()

    @contextmanager
    def mutation(self, id_, expected):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            t = self._get(c, id_)
            if type(expected) is not int or expected != t["revision"]:
                raise ConfigError("Trace revision conflict; read current state before writing")
            yield c, t
            c.commit()

    def _get(self, c, id_):
        row = c.execute("SELECT snapshot FROM traces WHERE id=?", (id_,)).fetchone()
        if row is None:
            raise ConfigError("Unknown TFW trace")
        return json.loads(row[0])

    def get(self, id_):
        with self.db() as c:
            return self._get(c, id_)

    def by_task(self, task_id):
        with self.db() as c:
            row = c.execute("SELECT snapshot FROM traces WHERE task_id=?", (task_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def approved_unstarted(self, role):
        with self.db() as c:
            return [t for row in c.execute("SELECT snapshot FROM traces") for t in [json.loads(row[0])]
                    if t["lifecycle"] == "TS_DRAFT" and t.get("plan_approved") and t["packet"]["role"].split("@", 1)[0] == role]

    def by_external(self, key):
        with self.db() as c:
            row = c.execute("SELECT snapshot FROM traces WHERE external_key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def list(self):
        with self.db() as c:
            return [{k: t[k] for k in ("id", "task_id", "tfw_id", "title", "lifecycle", "revision", "plan_approved")}
                    for row in c.execute("SELECT snapshot FROM traces ORDER BY rowid DESC LIMIT 200")
                    for t in [json.loads(row[0])]]

    def _save(self, c, t, kind, actor, detail):
        prev = c.execute("SELECT hash FROM events WHERE trace_id=? ORDER BY seq DESC LIMIT 1", (t["id"],)).fetchone()
        previous = prev[0] if prev else "0" * 64
        t["revision"] += 1
        t["updated"] = stamp()
        event = {"trace_id": t["id"], "revision": t["revision"], "time": t["updated"],
                 "kind": kind, "on_behalf_of": t["owner"], "writer": actor,
                 "snapshot_digest": digest(t), "detail": detail, "previous": previous}
        c.execute("INSERT INTO events(trace_id,previous,hash,body) VALUES(?,?,?,?)",
                  (t["id"], previous, digest(event), encoded(event)))
        c.execute("UPDATE traces SET snapshot=? WHERE id=?", (encoded(t), t["id"]))

    def validate_plan(self, spec, packet):
        if not isinstance(spec, dict) or not isinstance(packet, dict):
            raise ConfigError("Plan and packet must be mappings")
        p = copy.deepcopy(spec)
        if not isinstance(packet.get("payload"), dict):
            raise ConfigError("packet.payload must be a mapping")
        if set(packet) - set("id kind role objective priority complexity risk max_cost_usd payload".split()):
            raise ConfigError("Packet fields must be stored execution fields; put acceptance/sources/scope in the plan or payload")
        nonempty(packet.get("kind"), "packet.kind")
        if packet.get("complexity", "normal") not in {"trivial", "low", "normal", "high", "extreme"} or packet.get("risk", "medium") not in {"low", "medium", "high", "critical"}:
            raise ConfigError("Invalid packet complexity/risk")
        if type(packet.get("priority", 10)) is not int:
            raise ConfigError("packet.priority must be an integer")
        for name in ("value", "owner"):
            nonempty(p.get(name), "plan." + name)
        for name in ("constraints", "acceptance_criteria", "verification_plan", "stop_conditions"):
            p[name] = texts(p.get(name), "plan." + name)
        nonempty(packet.get("objective"), "packet.objective")
        role = str(packet.get("role"))
        if "@" in role:  # role@house pins a Wasm task to one fleet anthill
            role, house = role.split("@", 1)
            if self.cfg["roles"].get(role, {}).get("runtime") != "wasm" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", house):
                raise ConfigError("Only Wasm roles may be pinned to a house")
        if role not in self.cfg["roles"] and role != "consortium":
            raise ConfigError("Unknown packet role")
        if packet.get("payload", {}).get("data_class") not in {"private", "external"}:
            raise ConfigError("Explicit private/external data_class required")
        budget = packet.get("max_cost_usd")
        if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget <= 0:
            raise ConfigError("Explicit positive finite packet budget required")
        limit = self.cfg["roles"].get(role, {}).get("max_cost_usd", self.cfg["budgets"]["default_task_usd"])
        if budget > limit:
            raise ConfigError("Packet budget exceeds configured role ceiling")
        if packet["payload"].get("allow_task_spawn"):
            raise ConfigError("TFW v1 does not grant task spawning")
        grant = packet['payload'].get('effect_permissions', [])
        if not isinstance(grant, list) or len(grant) > self.cfg['effects']['max_per_candidate'] or any(not isinstance(x,str) or x not in self.cfg['effects']['connectors'] for x in grant) or len(set(grant)) != len(grant):
            raise ConfigError('effect_permissions must be a bounded list of distinct configured connector names')
        p.setdefault("sources", [])
        p.setdefault("alternatives", [])
        p.setdefault("unknowns", [])
        encoded(p)
        return p

    def create(self, spec, packet, *, external_key=None):
        packet = copy.deepcopy(packet)
        if self.food is not None and isinstance(packet, dict) and isinstance(packet.get('payload'), dict):
            self.food.prepare_packet(packet)
        p = self.validate_plan(spec, packet)
        id_ = str(uuid.uuid4())
        packet = copy.deepcopy(packet)
        packet["id"] = str(uuid.UUID(packet.get("id") or id_))
        packet.setdefault("priority", 10)
        packet.setdefault("complexity", "normal")
        packet.setdefault("risk", "medium")
        packet["max_cost_usd"] = float(packet["max_cost_usd"])
        packet["payload"]["tfw_trace_id"] = id_
        now = stamp()
        tfw_id = self.cfg["tfw"]["task_prefix"] + "_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S") + "_T" + uuid.uuid4().hex[:8].upper()
        t = {"id": id_, "task_id": packet["id"], "tfw_id": tfw_id, "title": packet["objective"],
             "owner": p["owner"], "plan": p, "packet": packet, "packet_digest": packet_digest(packet),
             "lifecycle": "TS_DRAFT", "revision": -1, "plan_approved": False,
             "created": now, "updated": now, "evidence": [], "reviews": []}
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO traces VALUES(?,?,?,?)", (id_, packet["id"], external_key, encoded(t)))
            self._save(c, t, "intent", p["owner"], {"plan": p, "packet_digest": t["packet_digest"]})
            c.commit()
        return t

    def approve(self, id_, expected, actor):
        with self.mutation(id_, expected) as (c, t):
            if t["lifecycle"] != "TS_DRAFT":
                raise ConfigError("Only a draft plan can be approved")
            if actor != t["owner"]:
                raise ConfigError("Plan approval attribution must match the declared owner")
            if not t["plan_approved"]:
                policy = {"config_digest": digest(self.cfg), "required_gates": copy.deepcopy(self.cfg["colony"]["required_gates"]),
                          "require_environment_evidence": self.cfg["tfw"]["require_environment_evidence"]}
                frozen = {"plan": t["plan"], "packet_digest": t["packet_digest"], "policy": policy}
                sha = digest(frozen)
                c.execute("INSERT OR IGNORE INTO plans VALUES(?,?)", (sha, encoded(frozen)))
                t.update(plan_approved=True, plan_digest=sha, policy=policy, approved_by=actor, approved_at=stamp())
                self._save(c, t, "plan_approved", actor, {"plan_digest": sha})
        return t

    def amend(self, id_, expected, actor, spec):
        with self.mutation(id_, expected) as (c, t):
            if t["plan_approved"] or t["lifecycle"] != "TS_DRAFT":
                raise ConfigError("Frozen plans cannot change; create a new trace with a predecessor reference")
            if actor != t["owner"] or spec.get("owner") != actor:
                raise ConfigError("Draft amendment must preserve the owner")
            t["plan"] = self.validate_plan(spec, t["packet"])
            self._save(c, t, "plan_amended", actor, {"plan": t["plan"]})
        return t

    def start(self, task, worker_id):
        t = self.by_task(task["id"])
        if t is None:
            raise ConfigError("Task has no TFW trace; register and approve its plan first")
        with self.mutation(t["id"], t["revision"]) as (c, t):
            row = c.execute("SELECT body FROM plans WHERE digest=?", (t.get("plan_digest", ""),)).fetchone()
            frozen = {"plan": t["plan"], "packet_digest": t["packet_digest"], "policy": t.get("policy")}
            if not t["plan_approved"] or not row or row[0] != encoded(frozen) or digest(frozen) != t["plan_digest"]:
                raise ConfigError("TFW approval or frozen-plan integrity missing")
            if t["policy"]["config_digest"] != digest(self.cfg):
                raise ConfigError("Config/policy differs from the approved epoch; create a new bounded trace")
            if packet_digest(task) != t["packet_digest"]:
                raise ConfigError("Execution packet differs from the approved plan")
            if t["lifecycle"] != "TS_DRAFT":
                raise ConfigError("TFW execution already started; inspect/recover instead of replaying")
            t.update(lifecycle="ONB", executor=worker_id)
            self._save(c, t, "execution_started", worker_id, {"plan_digest": t["plan_digest"]})
        return {"trace_id": t["id"], "tfw_id": t["tfw_id"], "plan_digest": t["plan_digest"], "plan": t["plan"]}

    def finish(self, task, result):
        t = self.by_task(task["id"])
        if not t or t["lifecycle"] != "ONB":
            return None
        with self.mutation(t["id"], t["revision"]) as (c, t):
            sha = result.get("result_artifact_sha256", "")
            if not re.fullmatch("[0-9a-f]{64}", sha) or packet_digest(task) != t["packet_digest"]:
                raise ConfigError("Result identity or approved packet mismatch")
            t.update(lifecycle="BLOCKED" if result.get("error_type") else "RF", result=copy.deepcopy(result), candidate_digest=sha)
            self._save(c, t, "result_recorded", t["executor"], {"candidate_digest": sha, "outcome": t["lifecycle"]})
        return t

    def evidence(self, id_, expected, actor, body):
        with self.mutation(id_, expected) as (c, t):
            if t["lifecycle"] not in {"RF", "REV"}:
                raise ConfigError("Evidence requires a completed candidate")
            if body.get("candidate_digest") != t["candidate_digest"] or body.get("plan_digest") != t["plan_digest"]:
                raise ConfigError("Evidence must name the current candidate and frozen plan digests")
            gates = body.get("gates")
            if not isinstance(gates, dict) or not gates or any(type(v) is not bool for v in gates.values()):
                raise ConfigError("Evidence gates must contain explicit booleans, including failures")
            texts(body.get("evidence_refs"), "evidence_refs")
            nonempty(body.get("rationale"), "evidence.rationale")
            if body.get("kind") not in {"gate", "environment"}:
                raise ConfigError("Evidence kind must be gate (controlled check) or environment (actual environment)")
            nonempty(body.get("environment"), "evidence.environment")
            entry = {**copy.deepcopy(body), "actor": actor, "time": stamp()}
            t["evidence"].append(entry)
            # New evidence invalidates the earlier review's sufficiency judgment.
            t.update(lifecycle="RF", reviews=[])
            self._save(c, t, "evidence_attached", actor, entry)
        return t

    def review(self, id_, expected, actor, body):
        with self.mutation(id_, expected) as (c, t):
            if t["lifecycle"] not in {"RF", "REV"} or not t["evidence"]:
                raise ConfigError("Review requires result and subject-bound evidence")
            if actor == t["executor"] or body.get("candidate_digest") != t["candidate_digest"]:
                raise ConfigError("Reviewer must differ from executor and name the exact candidate")
            if body.get("verdict") not in {"approve", "revise", "reject"}:
                raise ConfigError("Review verdict must be approve|revise|reject")
            nonempty(body.get("rationale"), "review.rationale")
            texts(body.get("evidence_refs"), "review.evidence_refs")
            available = {ref for item in t["evidence"] for ref in item["evidence_refs"]}
            if not set(body["evidence_refs"]) <= available:
                raise ConfigError("Reviewer cites evidence outside the recorded candidate")
            t["reviews"].append({**copy.deepcopy(body), "reviewer": actor, "time": stamp(), "evidence_digest": digest(t["evidence"])})
            t["lifecycle"] = "REV"
            self._save(c, t, "review_recorded", actor, t["reviews"][-1])
        return t

    def accept(self, id_, expected, actor, rationale, commit, prepare=None, promote=None):
        nonempty(rationale, "acceptance.rationale")
        with self.mutation(id_, expected) as (c, t):
            if actor != t["owner"]:
                raise ConfigError("Acceptance attribution must match the owner")
            if t["lifecycle"] == "DONE":
                return t
            if t.get("policy", {}).get("config_digest") != digest(self.cfg):
                raise ConfigError("Config/policy changed since approval; acceptance needs a new bounded trace")
            if t["lifecycle"] != "REV" or not t["reviews"] or t["reviews"][-1]["verdict"] != "approve":
                raise ConfigError("A positive separate review is required before acceptance")
            if t["reviews"][-1]["evidence_digest"] != digest(t["evidence"]):
                raise ConfigError("Review is stale after evidence changes")
            gates = {}
            for item in t["evidence"]:
                gates.update(item["gates"])
            if any(gates.get(k) is not True for k in self.cfg["colony"]["required_gates"]) or any(v is not True for v in gates.values()):
                raise ConfigError("Required gates are absent or a recorded gate failed")
            if self.cfg["tfw"]["require_environment_evidence"] and not any(e["kind"] == "environment" for e in t["evidence"]):
                raise ConfigError("Actual environment evidence is required by config")
            if prepare:
                prepare(c, t)
            decision = commit(t, gates, rationale)
            if promote:
                promotion = promote(c, t, actor, rationale)
                if promotion:
                    t['sle_commit'] = promotion
            t.update(lifecycle="DONE", accepted_by=actor, acceptance_rationale=rationale, colony_decision=decision,
                     knowledge_disposition="candidate only; explicit human consolidation required")
            self._save(c, t, "accepted", actor, {"decision": decision, "rationale": rationale})
        return t

    def reject(self, id_, expected, actor, rationale, commit=None):
        nonempty(rationale, "rejection.rationale")
        with self.mutation(id_, expected) as (c, t):
            if t["lifecycle"] in {"ONB", "DONE", "REJECTED"}:
                raise ConfigError("Cannot reject an active or terminal trace; stop/reconcile its SVE task first")
            if commit:
                commit(t)
            t.update(lifecycle="REJECTED", rejection_rationale=rationale)
            self._save(c, t, "rejected", actor, {"rationale": rationale})
        return t

    def export(self, id_):
        with self.db() as c:
            c.execute("BEGIN")
            t = self._get(c, id_)
            events = [dict(r) for r in c.execute("SELECT * FROM events WHERE trace_id=? ORDER BY seq", (id_,))]
            previous = "0" * 64
            for event in events:
                if event["previous"] != previous or digest(json.loads(event["body"])) != event["hash"]:
                    raise ConfigError("Trace journal integrity failure")
                previous = event["hash"]
            if not events or json.loads(events[-1]["body"])["snapshot_digest"] != digest(t):
                raise ConfigError("Trace snapshot does not match its journal")
        ident = t["tfw_id"]
        files = {"README.md": "# Read-only SVE × TFW trace export\n\nSQLite on the serving cell is authoritative. Editing this export grants no authority.\nTFW: Sanzhar Aubakirov, https://github.com/saubakirov/trace-first-starter (MIT).\n",
                 "trace.json": json.dumps(t, ensure_ascii=False, indent=2) + "\n",
                 "status.md": "# " + ident + "\n\nLifecycle: " + t["lifecycle"] + "\nRevision: " + str(t["revision"]) + "\nOwner: " + t["owner"] + "\nNext: " + {"TS_DRAFT": "owner approves plan, then submits", "ONB": "executor returns result; interrupted runs require recovery", "RF": "attach actual evidence and obtain separate review", "REV": "owner accepts or opens bounded rework", "DONE": "closed; knowledge remains a candidate", "BLOCKED": "inspect failure; create bounded corrective work", "REJECTED": "closed unsuccessfully; preserve trace"}[t["lifecycle"]] + "\n",
                 f"HL-{ident}.md": "# Goal and value\n\n" + t["title"] + "\n\n" + t["plan"]["value"] + "\n",
                 f"TS__{ident}.md": "# Bounded plan\n\nApproval: " + str(t["plan_approved"]) + "\nPlan SHA-256: " + t.get("plan_digest", "not approved") + "\n\n```json\n" + json.dumps(t["plan"], ensure_ascii=False, indent=2) + "\n```\n",
                 "NOTICE.md": "This is an adapted SVE runtime realization, not a native TFW Full task. TFW UUID/SQLite authority, hash epochs and compressed artifacts are declared adapter choices. Native upstream remains unchanged under third_party/.\n"}
        if t.get("result"):
            files[f"RF__{ident}.md"] = "# Candidate result\n\nCandidate SHA-256: " + t["candidate_digest"] + "\n\n```json\n" + json.dumps(t["result"], ensure_ascii=False, indent=2) + "\n```\n"
        if t["reviews"]:
            files[f"REVIEW__{ident}.md"] = "# Separate review\n\n```json\n" + json.dumps(t["reviews"], ensure_ascii=False, indent=2) + "\n```\n"
        files["evidence.json"] = json.dumps(t["evidence"], ensure_ascii=False, indent=2) + "\n"
        project = Path(__file__).resolve().parent.parent
        for name, source in {"LICENSE": project / "LICENSE", "TFW-MIT-LICENSE": project / "third_party/trace-first-starter-master/LICENSE", "THIRD_PARTY_NOTICES.md": project / "THIRD_PARTY_NOTICES.md"}.items():
            if source.is_file():
                files[name] = source.read_text()
        for event in events:
            files[f"journal/{event['seq']:08d}__{event['hash'][:16]}.json"] = event["body"] + "\n"
        return {"tfw_id": ident, "revision": t["revision"], "files": files, "sha256": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()}}

    def quarantine(self, id_, expected, actor, rationale, commit):
        nonempty(rationale, "quarantine.rationale")
        with self.mutation(id_, expected) as (c, t):
            if t["lifecycle"] not in {"RF", "REV"}:
                raise ConfigError("Quarantine requires a returned candidate; active execution must be stopped separately")
            commit(t)
            t.update(lifecycle="BLOCKED", quarantine_rationale=rationale)
            self._save(c, t, "quarantined", actor, {"rationale": rationale})
        return t


class TraceService:
    """Authenticated HTTP calls supply the human key transiently, never from env."""
    def __init__(self, store, worker, cell=None):
        self.store, self.worker, self.cell = store, worker, cell

    def verify_refs(self, refs):
        texts(refs, "artifact references")
        for sha in refs:
            if not re.fullmatch("[0-9a-f]{64}", sha):
                raise ConfigError("References must be content-addressed SVE artifacts")
            raw = request(self.worker.api + "/v1/artifacts/" + sha, self.worker.token, timeout=30, raw_response=True)
            if hashlib.sha256(raw).hexdigest() != sha:
                raise ConfigError("Artifact checksum mismatch")

    def action(self, id_, action, body, human_token):
        actor = nonempty(body.get("actor"), "actor")
        expected = body.get("expected_revision")
        if action == "approve-plan":
            t = self.store.approve(id_, expected, actor)
            self.worker.colony("/v1/tasks", t["packet"], "POST")
            return self.store.get(id_)
        if action == "amend":
            return self.store.amend(id_, expected, actor, body["plan"])
        if action == "evidence":
            self.verify_refs(body.get("evidence_refs"))
            return self.store.evidence(id_, expected, actor, body)
        if action == "review":
            self.verify_refs(body.get("evidence_refs"))
            return self.store.review(id_, expected, actor, body)
        if action == "accept":
            def commit(t, gates, rationale):
                task = self.worker.colony("/v1/tasks/" + t["task_id"])
                if packet_digest(task) != t["packet_digest"] or (task.get("result") or {}).get("result_artifact_sha256") != t["candidate_digest"]:
                    raise ConfigError("SVE task/result differs from the reviewed candidate")
                self.verify_refs([t["candidate_digest"]] + [ref for e in t["evidence"] for ref in e["evidence_refs"]])
                if task.get("status") == "completed":
                    return {"status": "completed", "reconciled": True, "task_id": t["task_id"]}
                if task.get("status") != "needs_human":
                    raise ConfigError("SVE task is not awaiting a human decision")
                api = self.worker.api
                request(api + "/v1/tasks/" + t["task_id"] + "/evidence", human_token,
                        {"actor": actor, "gates": gates, "evidence_refs": sorted({ref for e in t["evidence"] for ref in e["evidence_refs"]}), "rationale": rationale}, method="POST", timeout=30)
                return request(api + "/v1/decisions/" + t["task_id"] + "/resolve", human_token,
                               {"actor": actor, "decision": "approve", "rationale": rationale}, method="POST", timeout=30)
            return self.store.accept(id_, expected, actor, body.get("rationale"), commit,
                                     self.cell.preflight if self.cell else None,
                                     self.cell.promote if self.cell else None)
        if action == "reject":
            def cancel(t):
                if not t["plan_approved"]:
                    return
                try:
                    task = self.worker.colony("/v1/tasks/" + t["task_id"])
                except RemoteError as e:
                    if e.status == 404:
                        return  # Approval may have survived a failed task submission.
                    raise
                if task.get("status") == "cancelled":
                    return  # Reconcile an earlier remote commit, without replaying it.
                request(self.worker.api + "/v1/decisions/" + t["task_id"] + "/resolve", human_token,
                        {"actor": actor, "decision": "reject", "rationale": body.get("rationale")}, method="POST", timeout=30)
            return self.store.reject(id_, expected, actor, body.get("rationale"), cancel)
        if action == "quarantine":
            def quarantine(t):
                request(self.worker.api + "/v1/decisions/" + t["task_id"] + "/resolve", human_token,
                        {"actor": actor, "decision": "quarantine", "rationale": body.get("rationale")}, method="POST", timeout=30)
            return self.store.quarantine(id_, expected, actor, body.get("rationale"), quarantine)
        if action == "recover":
            t = self.store.get(id_)
            if expected != t["revision"] or t["lifecycle"] != "ONB":
                raise ConfigError("Recovery requires current revision and interrupted ONB")
            task = self.worker.colony("/v1/tasks/" + t["task_id"])
            if task.get("status") not in {"needs_human", "quarantined"}:
                raise ConfigError("No completed SVE result to recover; do not replay automatically")
            self.verify_refs([(task.get("result") or {}).get("result_artifact_sha256", "")])
            return self.store.finish(task, task["result"])
        raise ConfigError("Unknown TFW action")
