"""Operational CLI. Never print generated credentials or source .env."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from .config import ConfigError, enabled, load, load_env
from .http import RemoteError, request
from .paperclip import provision
from .render import init, render

ROOT = Path(__file__).resolve().parent.parent


def apply_vendor_patches(root, name, dest):
    for patch in sorted((Path(root) / "patches" / name).glob("*.patch")):
        base = ["git", "-C", str(dest), "apply"]
        if subprocess.run(base + ["--check", str(patch)], capture_output=True).returncode == 0:
            subprocess.run(base + [str(patch)], check=True)
            status = "applied"
        elif subprocess.run(base + ["--reverse", "--check", str(patch)], capture_output=True).returncode != 0:
            raise ConfigError(f"{name} patch does not apply: {patch.name}")
        else:
            status = "already present"
        print(f"{name}: patch {patch.name} {status}")


def vendor(cfg, root):
    for name in ("paperclip", "hermes"):
        spec = cfg[name]
        if not spec["enabled"] or name not in cfg["deployment"]["profiles"]:
            continue
        dest = Path(root) / ".vendor" / name
        if not dest.exists():
            dest.parent.mkdir(exist_ok=True)
            subprocess.run(["git", "clone", "--depth", "1", "--branch", spec["ref"], spec["source"], str(dest)], check=True)
        commit = subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
        if commit != spec["commit"]:
            raise ConfigError(f"{name} source commit differs from config; inspect checkout")
        apply_vendor_patches(root, name, dest)
        print(f"{name}: pinned source {spec['ref']} verified")


def compose(cfg, args):
    cmd = ["docker", "compose", "--project-directory", str(ROOT)]
    for profile in cfg["deployment"]["profiles"]:
        cmd += ["--profile", profile]
    return subprocess.run(cmd + args, cwd=ROOT, check=True)


def readiness(cfg, *, live=False):
    checks = [{"check": "yaml", "ok": True}, {"check": "python", "ok": sys.version_info >= (3, 11)}, {"check": "docker_cli", "ok": bool(shutil.which("docker"))}]
    if shutil.which("docker"):
        for args, name in ((["docker", "compose", "version"], "compose_v2"), (["docker", "info"], "docker_daemon")):
            p = subprocess.run(args, capture_output=True, timeout=15)
            checks.append({"check": name, "ok": p.returncode == 0})
    if live:
        if cfg['digestion']['role'] == 'replica':
            m = cfg['digestion']['mcp']
            urls = [('food-mcp', f"http://{m['host']}:{m['port']}/healthz", None)]
        else:
            urls = [("colony", cfg["colony"]["host_url"] + "/healthz", None), ("gateway", cfg["gateway"]["host_url"] + "/v1/models", os.environ["GATEWAY_CLIENT_TOKEN"])]
        if cfg['digestion']['role'] != 'replica' and cfg["paperclip"]["enabled"]:
            urls.append(("paperclip", cfg["paperclip"]["host_url"] + "/api/health", None))
        for name, inst in (cfg["hermes"]["instances"].items() if cfg['digestion']['role'] != 'replica' else []):
            if inst["mode"] == "managed" and not inst["allow_internet"]:
                # Internal-only network publishes no host port; probe the path the colony uses.
                code = "import os,sys,urllib.request as u; u.urlopen(u.Request(sys.argv[1] + '/v1/models', headers={'Authorization': 'Bearer ' + os.environ[sys.argv[2]]}), timeout=5)"
                p = subprocess.run(["docker", "compose", "-p", cfg["deployment"]["name"], "exec", "-T", "integration", "python3", "-c", code, inst["api_url"], inst["api_key_env"]], capture_output=True, cwd=ROOT)
                checks.append({"check": "hermes:" + name, "ok": p.returncode == 0})
                continue
            u = f"http://{cfg['deployment']['bind_host']}:{inst['host_port']}" if inst["mode"] == "managed" else inst["api_url"]
            urls.append(("hermes:" + name, u + "/v1/models", os.environ[inst["api_key_env"]]))
        for name, url_, token in urls:
            try:
                result = request(url_, token, timeout=5)
                ok = bool(result) and result.get("ok", True) is not False
                checks.append({"check": name, "ok": ok})
            except RemoteError as e:
                checks.append({"check": name, "ok": False, "http_status": e.status})
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "enabled_models": [x for x in cfg["models"] if enabled(cfg, x)]}


def main():
    parser = argparse.ArgumentParser()
    if len(sys.argv) > 1 and sys.argv[1] == 'food':
        from .food_cli import main as food_main
        food_main(sys.argv[2:])
        return
    parser.add_argument("command", choices=["init", "render", "vendor", "up", "down", "status", "logs", "doctor", "validate", "test", "paperclip-provision", "issue", "goal", "hive", "tfw", "material", "sle", "models-pull", "quota-route", "operations", "local-health", "evidence-submit", "resolve", "legacy", "backup", "restore-test"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--config", default=str(ROOT / "config/colony.yaml"))
    a, unknown = parser.parse_known_args()
    if unknown and a.command not in {"up", "down", "status", "logs", "hive", "tfw", "material", "sle"}:
        parser.error("Unrecognized arguments: " + " ".join(unknown))
    a.args.extend(unknown)
    try:
        if a.command == "local-health":
            request("http://127.0.0.1:8090/healthz", timeout=3)
            return
        if a.command == "init":
            init(ROOT)
            print("Initialized v1.2. Edit config/colony.yaml and .env, then ./colony.sh up")
            return
        if a.command == "test":
            p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT)
            raise SystemExit(p.returncode)
        load_env(ROOT / ".env", override=True)
        cfg = load(a.config, secrets=a.command not in {"validate", "vendor"})
        if a.command == "validate":
            subprocess.run([sys.executable, "-m", "compileall", "-q", "sve_runtime", "tools", "scripts"], cwd=ROOT, check=True)
            print("YAML and Python syntax OK")
        elif a.command == "render":
            render(ROOT, cfg)
            print("Compose, scoped secrets and compatibility configs regenerated")
        elif a.command == "vendor":
            vendor(cfg, ROOT)
        elif a.command == "up":
            render(ROOT, cfg)
            vendor(cfg, ROOT)
            compose(cfg, ["up", "-d", "--build"] + a.args)
        elif a.command in {"status", "logs", "down"}:
            compose(cfg, ({"status": ["ps"], "logs": ["logs", "--tail=100"], "down": ["down"]}[a.command]) + a.args)
        elif a.command == "doctor":
            value = readiness(cfg, live=a.live)
            print(json.dumps(value, indent=2))
            raise SystemExit(0 if value["ok"] else 1)
        elif a.command == "paperclip-provision":
            print(json.dumps(provision(cfg, ROOT, dry_run=a.dry_run), ensure_ascii=False, indent=2))
        elif a.command in {"quota-route", "issue"}:
            reg = json.loads((ROOT / "runtime/paperclip/agents.json").read_text())
            api, token = cfg["paperclip"]["host_url"].rstrip("/"), os.environ["PAPERCLIP_BOARD_TOKEN"]
            req = lambda path, body=None, method="GET": request(api + path, token, body, method=method, timeout=30)
            if a.command == "quota-route":
                from .quota_router import route
                print(json.dumps(route(req, reg["company_id"], ROOT / "runtime/paperclip/quota_paused.json", int(a.args[0]) if a.args else 80), indent=2))
            else:  # issue AGENT_NAME TITLE DESCRIPTION_FILE [PROJECT]: board-created task for one (subscription) agent
                from .paperclip import _list
                company = f"/api/companies/{reg['company_id']}"
                agents = {x["name"]: x["id"] for x in _list(req(company + "/agents"))}
                if len(a.args) not in {3, 4} or a.args[0] not in agents:
                    raise ConfigError("issue AGENT_NAME TITLE DESCRIPTION_FILE [PROJECT] with a provisioned agent name")
                body = {"title": a.args[1], "description": Path(a.args[2]).read_text(), "assigneeAgentId": agents[a.args[0]], "status": "todo"}
                if len(a.args) == 4:  # one Paperclip project per research line keeps the dashboard readable
                    projects = {x["name"]: x["id"] for x in _list(req(company + "/projects"))}
                    body["projectId"] = projects.get(a.args[3]) or req(company + "/projects", {"name": a.args[3]}, "POST")["id"]
                issue = req(company + "/issues", body, "POST")
                print(json.dumps({k: issue.get(k) for k in ("id", "identifier", "title", "status", "assigneeAgentId")}, indent=2))
        elif a.command == "models-pull":
            for model in {cfg["food"]["chat_model"], cfg["food"]["embed_model"]}:
                compose(cfg, ["exec", "-T", "ollama", "ollama", "pull", model])
        elif a.command == "operations":
            print(json.dumps(request(cfg["gateway"]["host_url"] + "/v1/operations", os.environ["COLONY_INTEGRATION_TOKEN"]), indent=2))
        elif a.command in {'material', 'sle'}:
            from .material_cli import run, sle
            print(json.dumps((run if a.command == 'material' else sle)(cfg, a.args), ensure_ascii=False, indent=2))
        elif a.command == "tfw":
            from .trace_cli import run
            print(json.dumps(run(cfg, a.args), ensure_ascii=False, indent=2))
        elif a.command == "hive":
            from .hive import run
            print(json.dumps(run(cfg, ROOT, a.args), ensure_ascii=False, indent=2))
        elif a.command == "evidence-submit":
            import yaml
            if len(a.args) != 2:
                raise ConfigError("evidence-submit TASK_ID EVIDENCE.yaml")
            task_id, filename = a.args
            task = request(cfg["colony"]["host_url"] + "/v1/tasks/" + task_id, os.environ["COLONY_HUMAN_TOKEN"])
            if (task.get("payload") or {}).get("tfw_trace_id"):
                raise ConfigError("This is a TFW task: use tfw evidence TRACE_ID FILE.yaml with explicit subject digests")
            spec = yaml.safe_load(Path(filename).read_text())
            token = os.environ["COLONY_HUMAN_TOKEN"]
            api = cfg["colony"]["host_url"]
            refs = []
            for file in spec["files"]:
                path = Path(filename).resolve().parent / file
                artifact = request(api + "/v1/artifacts", token, path.read_bytes(), method="POST")
                refs.append(artifact["sha256"])
            body = {"actor": spec.get("actor", "human-operator"), "gates": spec["gates"], "evidence_refs": refs, "rationale": spec["rationale"]}
            print(json.dumps(request(api + f"/v1/tasks/{task_id}/evidence", token, body, method="POST"), indent=2))
        elif a.command == "resolve":
            if len(a.args) < 2 or a.args[1] not in {"approve", "quarantine", "reject"}:
                raise ConfigError("resolve TASK_ID approve|quarantine|reject [RATIONALE]")
            task = request(cfg["colony"]["host_url"] + "/v1/tasks/" + a.args[0], os.environ["COLONY_HUMAN_TOKEN"])
            trace_id = (task.get("payload") or {}).get("tfw_trace_id")
            if trace_id:
                from .trace_cli import run
                command = "accept" if a.args[1] == "approve" else a.args[1]
                print(json.dumps(run(cfg, [command, trace_id] + a.args[2:]), ensure_ascii=False, indent=2))
                return
            body = {"actor": "human-operator", "decision": a.args[1], "rationale": " ".join(a.args[2:]) or None}
            print(json.dumps(request(cfg["colony"]["host_url"] + f"/v1/decisions/{a.args[0]}/resolve", os.environ["COLONY_HUMAN_TOKEN"], body, method="POST"), indent=2))
        elif a.command == "legacy":
            from .legacy import run
            run(cfg, ROOT, a.args)
        elif a.command in {"backup", "restore-test"}:
            from .backup import backup, restore_test
            if a.command == "restore-test" and len(a.args) != 1:
                raise ConfigError("restore-test BACKUP_DIRECTORY")
            value = backup(cfg, ROOT) if a.command == "backup" else restore_test(ROOT, a.args[0])
            print(json.dumps(value, indent=2))
        elif a.command == "goal":
            if not a.args:
                raise ConfigError("goal requires a YAML path")
            import yaml
            goal = yaml.safe_load(Path(a.args[0]).read_text())
            role = goal.get("role", "architect")
            if role not in cfg["roles"]:
                raise ConfigError("Unknown goal role")
            packet = {"kind": "human-goal", "role": role, "objective": goal["objective"], "priority": int(goal.get("priority", 10)), "complexity": goal.get("complexity", "normal"), "risk": goal.get("risk", "medium"), "payload": {**goal, "allow_task_spawn": False, "data_class": goal.get("data_class", cfg["autonomy"]["default_data_class"])}, "max_cost_usd": min(float((goal.get("budget") or {}).get("planning_usd", cfg["roles"][role]["max_cost_usd"])), cfg["roles"][role]["max_cost_usd"])}
            if cfg["tfw"]["enabled"]:
                from .trace_cli import create_goal
                value = create_goal(cfg, goal, packet)
                print(json.dumps({"trace_id": value["id"], "lifecycle": value["lifecycle"], "next": "./colony.sh tfw approve-plan " + value["id"]}, ensure_ascii=False, indent=2))
            else:
                print(json.dumps(request(cfg["colony"]["host_url"] + "/v1/tasks", os.environ["COLONY_API_TOKEN"], packet, method="POST"), indent=2))
    except (ConfigError, RemoteError, subprocess.CalledProcessError, OSError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
