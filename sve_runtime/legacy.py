"""Host environment for preserved ingestion/maintenance tools."""
import os
import subprocess
import sys
from urllib.parse import quote
from .config import ConfigError
from .render import dump


def run(cfg, root, args):
    if not args:
        raise ConfigError("Missing legacy operation")
    command, *rest = args
    env = os.environ.copy()
    d = cfg["deployment"]
    host = d["bind_host"]
    env.update(COLONY_API_URL=cfg["colony"]["host_url"], LLM_GATEWAY_URL=cfg["gateway"]["host_url"], LITELLM_MASTER_KEY=os.environ["GATEWAY_CLIENT_TOKEN"], QDRANT_URL=f"http://{host}:{d['qdrant_port']}", OLLAMA_URL=f"http://{host}:{d['ollama_port']}", DATABASE_URL=f"postgres://colony:{quote(os.environ['POSTGRES_PASSWORD'], safe='')}@{host}:{d['postgres_port']}/colony")
    import yaml
    f = yaml.safe_load((root / "config/food_pipeline.yaml").read_text())
    f["embedding"]["base_url"] = env["OLLAMA_URL"]
    f["local_deliberation"]["base_url"] = env["OLLAMA_URL"]
    f["vector_store"]["url"] = env["QDRANT_URL"]
    host_cfg = root / "runtime/food.host.yaml"
    dump(host_cfg, f)
    base = [sys.executable]
    if command == "food":
        if not rest:
            raise ConfigError("food PATH [TAG]")
        cmd = base + [str(root / "tools/food_intelligence.py"), "index", "--config", str(host_cfg), "--path", rest[0], "--tag", rest[1] if len(rest) > 1 else "research"]
    elif command in {"digest", "cycle"}:
        if not rest:
            raise ConfigError(command + " QUESTION")
        cmd = base + [str(root / "tools/food_intelligence.py"), command, "--config", str(host_cfg), "--query", rest[0]]
    elif command in {"janitor-scan", "janitor-submit"}:
        cmd = base + [str(root / "tools/janitor_optimizer.py"), "scan" if command.endswith("scan") else "submit", "--path", rest[0] if rest else ".", "--config", str(root / "config/maintenance.yaml")]
    elif command == "self-feed":
        cmd = base + [str(root / "tools/food_intelligence.py"), "index", "--config", str(host_cfg), "--path", str(root), "--tag", "colony-kernel"]
    else:
        raise ConfigError("Unsupported legacy operation")
    subprocess.run(cmd, env=env, check=True)
