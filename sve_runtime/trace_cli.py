"""Human-operated TFW routes. Secrets never enter plan/export bodies."""
import json
import hashlib
import os
from pathlib import Path
import yaml
from .config import ConfigError, UniqueLoader
from .http import request


def read(path):
    obj = yaml.load(Path(path).read_text(), Loader=UniqueLoader)
    if not isinstance(obj, dict):
        raise ConfigError("TFW input must be a mapping")
    return obj


def create_goal(cfg, goal, packet):
    plan = {"owner": goal.get("owner", cfg["tfw"]["default_owner"]),
            "value": goal.get("value", goal["objective"]),
            "constraints": goal.get("constraints", ["Advisory proposal only; canonical repository remains read-only"]),
            "acceptance_criteria": goal.get("acceptance", ["Human assesses a sourced proposal against the objective"]),
            "verification_plan": goal.get("verification_plan", ["Attach artifact-backed checks for the configured SVE gates; identify the actual environment"]),
            "stop_conditions": goal.get("stop_conditions", ["Budget exceeded", "Unapproved scope or irreversible external action", "Missing evidence or conflicting requirements"]),
            "sources": goal.get("source_refs", []), "alternatives": goal.get("alternatives", []),
            "unknowns": goal.get("unknowns", ["Planning result does not establish implementation correctness"])}
    return request(cfg["gateway"]["host_url"] + "/v1/tfw/create", os.environ["COLONY_HUMAN_TOKEN"], {"plan": plan, "packet": packet}, method="POST", timeout=30)


def run(cfg, args):
    if not args:
        raise ConfigError("tfw create|list|status|approve-plan|amend|evidence|review|accept|reject|recover|export|economics")
    command = args[0]
    api = cfg["gateway"]["host_url"] + "/v1/tfw"
    token = os.environ["COLONY_HUMAN_TOKEN"]
    if command == "list" and len(args) == 1:
        return request(api, token, timeout=30)
    if command == "create" and len(args) == 2:
        return request(api + "/create", token, read(args[1]), method="POST", timeout=30)
    if len(args) < 2:
        raise ConfigError("TFW command requires a trace UUID")
    id_ = args[1]
    t = request(api + "/" + id_, token, timeout=30)
    if command == "status" and len(args) == 2:
        return t
    if command == "economics" and len(args) == 2:
        return request(api + "/" + id_ + "/economics", token, timeout=30)
    if command == "export" and len(args) == 3:
        export = request(api + "/" + id_ + "/export", token, timeout=30)
        root = Path(args[2]).resolve() / export["tfw_id"]
        for name, text in export["files"].items():
            if hashlib.sha256(text.encode()).hexdigest() != export["sha256"].get(name):
                raise ConfigError("Trace export checksum mismatch")
        # Refuse an existing destination; do not overwrite another person's trace.
        root.mkdir(parents=True, exist_ok=False, mode=0o700)
        for name, text in export["files"].items():
            path = root / name
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ConfigError("Invalid trace export member")
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.write_text(text)
            path.chmod(0o600)
        (root / "SHA256SUMS.json").write_text(json.dumps(export["sha256"], indent=2) + "\n")
        return {"export": str(root), "revision": export["revision"], "authority": "read-only export; serving cell SQLite remains authoritative"}
    body = {"actor": t["owner"], "expected_revision": t["revision"]}
    if command in {"approve-plan", "recover"} and len(args) == 2:
        pass
    elif command in {"accept", "reject", "quarantine"} and len(args) >= 3:
        body["rationale"] = " ".join(args[2:])
    elif command in {"amend", "evidence", "review"} and len(args) == 3:
        spec = read(args[2])
        if command == "amend":
            body["plan"] = spec
        else:
            body.update(spec)
            body["expected_revision"] = t["revision"]
            if spec.get("candidate_digest") != t.get("candidate_digest"):
                raise ConfigError("Input must name the current candidate_digest explicitly")
            if command == "evidence":
                if spec.get("plan_digest") != t.get("plan_digest"):
                    raise ConfigError("Input must name the approved plan_digest explicitly")
                refs = list(body.get("evidence_refs", []))
                for name in spec.get("files", []):
                    path = Path(args[2]).resolve().parent / name
                    raw = path.read_bytes()
                    if len(raw) > 1024 * 1024:
                        raise ConfigError("TFW evidence file exceeds 1 MiB; upload separately and supply its hash")
                    artifact = request(cfg["colony"]["host_url"] + "/v1/artifacts", token, raw, method="POST", timeout=30)
                    refs.append(artifact["sha256"])
                body.pop("files", None)
                body["evidence_refs"] = refs
    else:
        raise ConfigError("Wrong TFW command/argument count")
    return request(api + "/" + id_ + "/" + command, token, body, method="POST", timeout=60)
