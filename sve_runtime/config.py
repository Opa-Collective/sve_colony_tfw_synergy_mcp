"""Strict YAML validation, safe dotenv parsing and privacy-aware routing."""
from __future__ import annotations
import ipaddress
import math
import os
import re
from pathlib import Path
from urllib.parse import urlparse
import yaml


class ConfigError(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    out = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in out:
            raise ConfigError(f"Duplicate YAML key: {key}")
        out[key] = loader.construct_object(value_node, deep=deep)
    return out


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def load_env(path, *, override=False):
    """Do not source dotenv as shell; reject expansions instead of executing them."""
    p = Path(path)
    if not p.exists():
        return {}
    out = {}
    for no, line in enumerate(p.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"{p.name}:{no}: expected KEY=value")
        key, val = line.split("=", 1)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ConfigError(f"{p.name}:{no}: invalid environment key")
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        if any(x in val for x in ("$(`", "$(", "`", "${", "\x00")):
            raise ConfigError(f"{p.name}:{no}: shell expansion is unsupported")
        out[key] = val
        if override or key not in os.environ:
            os.environ[key] = val
    return out


def secret(name):
    val = os.getenv(name, "")
    if len(val) < 20 or val.startswith("change-me"):
        raise ConfigError(f"Missing or short secret: {name}")
    return val


def url(value, name):
    p = urlparse(str(value))
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ConfigError(f"Invalid HTTP URL: {name}")
    return str(value).rstrip("/")


def _positive(value, name, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise ConfigError(f"Invalid nonnegative/positive number: {name}")


def load(path="config/colony.yaml", *, secrets=False):
    cfg = yaml.load(Path(path).read_text(), Loader=UniqueLoader)
    if not isinstance(cfg, dict) or str(cfg.get("version")) != "1.2.0":
        raise ConfigError("version must be 1.2.0; migrate v1.1 config using docs/dao/v1_2/MIGRATION_v1_2.md")
    sections = {"deployment", "colony", "paperclip", "hermes", "gateway", "providers", "models", "roles", "review", "budgets", "autonomy", "food", "maintenance", "tfw", "version", "materials", "wasm", "sle", "effects", "digestion"}
    if set(cfg) - sections or sections - set(cfg):
        raise ConfigError(f"Unknown/missing top-level sections: {sorted(set(cfg) ^ sections)}")
    fixed_keys = {
        "materials": "enabled max_upload_bytes max_unpacked_bytes max_archive_files max_pdf_pages max_text_bytes parse_timeout_seconds",
        "wasm": "enabled max_module_bytes max_memory_bytes fuel timeout_seconds max_input_bytes max_output_bytes max_concurrency",
        "sle": "enabled signing_key_env enforce_effect_boundary max_outputs max_body_bytes",
        "effects": "enabled auto_dispatch allow_http_loopback max_per_candidate max_payload_bytes connectors",
        "tfw": "enabled require_approved_plan require_environment_evidence task_prefix default_owner",
        "deployment": "name profiles bind_host public_bind_acknowledged api_port gateway_port postgres_port qdrant_port ollama_port state_dir projects_dir images nodes",
        "colony": "internal_url host_url lease_seconds poll_seconds worker_id worker_roles required_gates",
        "paperclip": "enabled source ref commit internal_url host_url port deployment_mode exposure allowed_hostnames company_name company_id heartbeat_seconds heartbeat_timeout_seconds callback_url roles agent_monthly_budget_usd report_estimated_costs",
        "hermes": "enabled source ref commit max_turns max_concurrent_runs terminal_timeout_seconds instances",
        "gateway": "upstream_url internal_url host_url request_timeout_seconds max_concurrency max_request_bytes max_input_bytes max_output_tokens retries retry_delay_seconds health_probe_timeout_seconds",
        "review": "reviewers adjudicator minimum_independent_families minimum_accept_fraction",
        "budgets": "daily_usd monthly_usd default_task_usd max_call_usd max_calls_per_task max_inflight accounting_timezone unknown_usage",
        "autonomy": "canonical_promotion allow_task_spawn max_generated_tasks max_spawn_depth default_data_class",
        "food": "enabled auto_digest auto_create_tasks chat_model embed_model embedding_base_url qdrant_url",
        "maintenance": "backup_dir retain_backups require_offsite_copy",
    }
    for section, fields in fixed_keys.items():
        if not isinstance(cfg[section], dict) or set(cfg[section]) != set(fields.split()):
            raise ConfigError(f"Unknown/missing settings or invalid mapping in {section}; start from colony.example.yaml")
    from .synergy_config import validate_synergy
    validate_synergy(cfg)
    from .food_config import validate as validate_food
    validate_food(cfg)
    if not re.fullmatch(r"[A-Z][A-Z0-9]*", str(cfg["tfw"]["task_prefix"])) or not isinstance(cfg["tfw"]["default_owner"], str) or not cfg["tfw"]["default_owner"].strip():
        raise ConfigError("Invalid tfw.task_prefix/default_owner")
    if cfg["tfw"]["enabled"] and not cfg["tfw"]["require_approved_plan"]:
        raise ConfigError("TFW enabled requires approved plans")
    if cfg["tfw"]["enabled"] and set(cfg["deployment"]["profiles"]) & {"agent", "worker", "consortium", "code-agent"}:
        raise ConfigError("Legacy workers bypass TFW; use the integration worker or disable TFW explicitly")
    variable_maps = [("providers", "kind enabled api_base api_key_env"), ("models", "provider model family data_class input_usd_per_million output_usd_per_million context_tokens billing"), ("roles", "runtime models complexity_routes instance independent_from_builder max_cost_usd")]
    for section, fields in variable_maps:
        if not isinstance(cfg[section], dict) or not cfg[section]:
            raise ConfigError(f"{section} must be a nonempty mapping")
        for name, value in cfg[section].items():
            if not isinstance(value, dict) or set(value) - set(fields.split()):
                raise ConfigError(f"Unknown settings or invalid mapping in {section}.{name}")
            required = set(fields.split()) - {"roles": {"complexity_routes", "instance", "independent_from_builder"}, "models": {"billing"}}.get(section, set())
            if required - set(value):
                raise ConfigError(f"Missing settings in {section}.{name}")
    for section, fields in {
        "tfw": ["enabled", "require_approved_plan", "require_environment_evidence"],
        "deployment": ["public_bind_acknowledged"], "paperclip": ["enabled", "report_estimated_costs"],
        "hermes": ["enabled"], "autonomy": ["allow_task_spawn"],
        "food": ["enabled", "auto_digest", "auto_create_tasks"], "maintenance": ["require_offsite_copy"],
    }.items():
        for field in fields:
            if not isinstance(cfg[section][field], bool):
                raise ConfigError(f"{section}.{field} must be a YAML boolean")
    for name, inst in cfg["hermes"]["instances"].items():
        if not isinstance(inst, dict) or set(inst) != set("mode default_model api_url api_key_env gateway_key_env host_port toolsets memory_enabled allow_internet".split()):
            raise ConfigError(f"Unknown/missing Hermes settings: {name}")
        if not isinstance(inst["memory_enabled"], bool) or not isinstance(inst["allow_internet"], bool):
            raise ConfigError(f"Hermes memory/internet settings must be YAML booleans: {name}")
    if cfg["food"]["enabled"] and not {"knowledge", "intelligence"} <= set(cfg["deployment"]["profiles"]):
        raise ConfigError("food.enabled needs knowledge and intelligence profiles")
    d = cfg["deployment"]
    seen_nodes = set()
    if not isinstance(d["nodes"], list):
        raise ConfigError("deployment.nodes must be a list")
    for node in d["nodes"]:
        if not isinstance(node, dict) or set(node) != {"name", "kind", "address", "profiles"} or node["kind"] not in {"linux", "mac"} or not isinstance(node["name"], str) or not re.fullmatch(r"[a-z][a-z0-9-]*", node["name"]) or node["name"] in seen_nodes or not isinstance(node["address"], str) or not node["address"] or not isinstance(node["profiles"], list):
            raise ConfigError("Invalid or duplicate deployment node")
        seen_nodes.add(node["name"])
    host = d["bind_host"]
    try:
        ip = ipaddress.ip_address(host)
        public = ip.is_unspecified or ip.is_global
    except ValueError:
        public = host != "localhost"
    if public and not d.get("public_bind_acknowledged"):
        raise ConfigError("Public bind requires deployment.public_bind_acknowledged=true")
    if cfg["paperclip"]["deployment_mode"] not in {"authenticated", "local_trusted"}:
        raise ConfigError("Invalid Paperclip deployment_mode")
    if cfg["paperclip"]["deployment_mode"] == "local_trusted" and host not in {"127.0.0.1", "localhost", "::1"}:
        raise ConfigError("local_trusted Paperclip is only permitted with loopback host publication")
    profiles = set(d["profiles"])
    valid_profiles = {"core", "llm", "integration", "paperclip", "hermes", "local-llm", "knowledge", "intelligence", "agent", "consortium", "code-agent", "janitor", "worker", "food-mcp", "food-sync", "food-backup"}
    if cfg['digestion']['role'] == 'replica' and profiles - {'food-mcp'}:
        raise ConfigError('Food replica deployment supports food-mcp only; never start an integration writer')
    if profiles - valid_profiles:
        raise ConfigError("Unknown Compose profiles")
    if profiles & {'food-mcp', 'food-sync', 'food-backup'} and not cfg['digestion']['enabled']:
        raise ConfigError('Food service profiles require digestion.enabled')
    if cfg['digestion']['role'] == 'primary' and profiles & {'food-mcp', 'food-sync', 'food-backup'} and 'integration' not in profiles:
        raise ConfigError('Primary food services require the integration profile')
    if any(set(n["profiles"]) - valid_profiles for n in d["nodes"]):
        raise ConfigError("Unknown deployment node profiles")
    if "paperclip" in profiles and not cfg["paperclip"]["enabled"]:
        raise ConfigError("paperclip profile requires paperclip.enabled")
    if "hermes" in profiles and not cfg["hermes"]["enabled"]:
        raise ConfigError("hermes profile requires hermes.enabled")
    for name, p in cfg["providers"].items():
        if not isinstance(p["enabled"], bool):
            raise ConfigError(f"providers.{name}.enabled must be a YAML boolean")
        if p["kind"] not in {"openai", "anthropic", "deepseek", "openrouter", "ollama"}:
            raise ConfigError(f"Unsupported provider kind: {name}")
        url(p["api_base"], f"providers.{name}.api_base")
        env = p.get("api_key_env", "")
        if env and not re.fullmatch(r"[A-Z][A-Z0-9_]*", env):
            raise ConfigError(f"Invalid credential env name for {name}")
        if secrets and cfg['digestion']['role'] != 'replica' and p["enabled"] and env and not os.getenv(env):
            raise ConfigError(f"Enabled provider {name} requires {env}")
    for name, m in cfg["models"].items():
        if m["provider"] not in cfg["providers"] or not m.get("family") or not m.get("model"):
            raise ConfigError(f"Invalid model: {name}")
        if m["data_class"] not in {"private", "external"} or m.get("billing", "api") not in TIERS:
            raise ConfigError(f"Invalid model data_class/billing: {name}")
        for k in ("input_usd_per_million", "output_usd_per_million"):
            _positive(m[k], f"models.{name}.{k}", allow_zero=True)
        _positive(m["context_tokens"], f"models.{name}.context_tokens")
        if m["data_class"] == "external" and (m["input_usd_per_million"] == 0 or m["output_usd_per_million"] == 0):
            raise ConfigError(f"External model {name} needs nonzero budgeting coefficients")
    for name, role in cfg["roles"].items():
        if role["runtime"] not in {"llm", "hermes", "wasm"} or (role["runtime"] != "wasm" and not role["models"]):
            raise ConfigError(f"Invalid role: {name}")
        if any(x not in cfg["models"] for x in role["models"]):
            raise ConfigError(f"Unknown model in role: {name}")
        if role["runtime"] == "hermes" and role.get("instance") not in cfg["hermes"]["instances"]:
            raise ConfigError(f"Missing Hermes instance for {name}")
        _positive(role["max_cost_usd"], f"roles.{name}.max_cost_usd")
        if role["runtime"] != "wasm" and not any(cfg["providers"][cfg["models"][x]["provider"]]["enabled"] for x in role["models"]):
            raise ConfigError(f"No enabled model for role: {name}")
    if any(x not in cfg["roles"] for x in cfg["paperclip"]["roles"]):
        raise ConfigError("Unknown Paperclip role")
    if any(x not in cfg["roles"] and x != "consortium" for x in cfg["colony"]["worker_roles"]):
        raise ConfigError("Unknown Colony worker role")
    if cfg["autonomy"]["canonical_promotion"] != "human":
        raise ConfigError("v1.1 requires human canonical promotion")
    if cfg["autonomy"]["allow_task_spawn"]:
        raise ConfigError("v1.1 integration does not yet implement autonomous task spawning; use explicit goals")
    if cfg["autonomy"]["default_data_class"] not in {"private", "external"}:
        raise ConfigError("Invalid autonomy.default_data_class")
    if not isinstance(cfg["colony"]["required_gates"], list) or not cfg["colony"]["required_gates"] or any(not isinstance(x, str) or not x or "," in x for x in cfg["colony"]["required_gates"]):
        raise ConfigError("colony.required_gates must be a nonempty list of gate names")
    for section in ("colony", "gateway"):
        for k, v in cfg[section].items():
            if k.endswith("_url"):
                url(v, f"{section}.{k}")
    for k in ("internal_url", "host_url", "callback_url"):
        url(cfg["paperclip"][k], f"paperclip.{k}")
    for name, inst in cfg["hermes"]["instances"].items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
            raise ConfigError("Hermes instance name must be a simple service identifier")
        if inst["mode"] not in {"managed", "external"} or inst["default_model"] not in cfg["models"]:
            raise ConfigError(f"Invalid Hermes instance: {name}")
        url(inst["api_url"], f"hermes.{name}.api_url")
        if not cfg["providers"][cfg["models"][inst["default_model"]]["provider"]]["enabled"]:
            raise ConfigError(f"Hermes default model disabled: {name}")
    for k in ("daily_usd", "monthly_usd", "default_task_usd", "max_call_usd", "max_calls_per_task", "max_inflight"):
        _positive(cfg["budgets"][k], f"budgets.{k}")
    if cfg["budgets"]["accounting_timezone"] != "UTC" or cfg["budgets"]["unknown_usage"] != "charge_reservation":
        raise ConfigError("Accounting uses UTC and charges unknown-usage reservations")
    for k in ("max_concurrency", "max_request_bytes", "max_input_bytes", "max_output_tokens", "request_timeout_seconds"):
        _positive(cfg["gateway"][k], f"gateway.{k}")
    if not isinstance(cfg["gateway"]["retries"], int) or not 0 <= cfg["gateway"]["retries"] <= 3:
        raise ConfigError("gateway.retries must be 0..3")
    if not 1 <= cfg["hermes"]["max_turns"] <= 50 or cfg["hermes"]["max_concurrent_runs"] != 1:
        raise ConfigError("Hermes needs 1..50 turns and max_concurrent_runs=1 for task accounting")
    if cfg["paperclip"]["heartbeat_timeout_seconds"] >= cfg["colony"]["lease_seconds"]:
        raise ConfigError("Colony lease must outlive Paperclip heartbeat timeout")
    for key in ("api_port", "gateway_port", "postgres_port", "qdrant_port", "ollama_port"):
        if not isinstance(d[key], int) or isinstance(d[key], bool) or not 1 <= d[key] <= 65535:
            raise ConfigError(f"Invalid port: deployment.{key}")
    ports = [d[x] for x in ("api_port", "gateway_port", "postgres_port", "qdrant_port", "ollama_port")]
    ports += [cfg["paperclip"]["port"]] + [i["host_port"] for i in cfg["hermes"]["instances"].values() if i["mode"] == "managed"]
    if cfg['digestion']['enabled']:
        ports.append(cfg['digestion']['mcp']['port'])
    if len(set(ports)) != len(ports):
        raise ConfigError("Published service ports must be distinct")
    _positive(cfg["maintenance"]["retain_backups"], "maintenance.retain_backups")
    integer_fields = {
        "gateway": ["max_concurrency", "max_request_bytes", "max_input_bytes", "max_output_tokens"],
        "budgets": ["max_calls_per_task", "max_inflight"],
        "maintenance": ["retain_backups"], "review": ["minimum_independent_families"],
        "hermes": ["max_turns", "max_concurrent_runs"],
    }
    for section, fields in integer_fields.items():
        for field in fields:
            value = cfg[section][field]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ConfigError(f"{section}.{field} must be a positive integer")
    for role in cfg["roles"].values():
        for routes in (role.get("complexity_routes") or {}).values():
            if not isinstance(routes, list) or not routes or any(x not in cfg["models"] for x in routes):
                raise ConfigError("Invalid complexity_routes model aliases")
    for k in ("minimum_independent_families",):
        _positive(cfg["review"][k], f"review.{k}")
    if cfg["review"]["adjudicator"] not in cfg["models"] or any(x not in cfg["models"] for x in cfg["review"]["reviewers"]):
        raise ConfigError("Unknown review model")
    fraction = cfg["review"]["minimum_accept_fraction"]
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not math.isfinite(fraction) or not 0 < fraction <= 1:
        raise ConfigError("review.minimum_accept_fraction must be in (0, 1]")
    if secrets and cfg['digestion']['role'] == 'replica':
        values = [secret(cfg['digestion']['mcp'][k]) for k in ('private_token_env', 'external_token_env')]
        if len(set(values)) != 2 or not re.fullmatch('[0-9a-f]{64}', os.getenv('TFW_HUMAN_TOKEN_SHA256', '')):
            raise ConfigError('Replica requires distinct food credentials and the primary human verifier hash')
    elif secrets:
        names = ["COLONY_API_TOKEN", "COLONY_HUMAN_TOKEN", "COLONY_INTEGRATION_TOKEN", "GATEWAY_CLIENT_TOKEN", "LITELLM_MASTER_KEY", "POSTGRES_PASSWORD", "BETTER_AUTH_SECRET", "PAPERCLIP_AGENT_JWT_SECRET", "PAPERCLIP_TOOL_ACTION_SIGNING_SECRET"]
        names += [v[k] for v in cfg["hermes"]["instances"].values() for k in ("api_key_env", "gateway_key_env")]
        if cfg['digestion']['enabled']:
            names += [cfg['digestion']['mcp'][k] for k in ('private_token_env', 'external_token_env')]
        values = [secret(n) for n in names]
        if len(set(values)) != len(values):
            raise ConfigError("Secrets for different trust domains must be distinct")
    return cfg


def enabled(cfg, alias):
    m = cfg["models"].get(alias)
    return bool(m and cfg["providers"][m["provider"]]["enabled"])


TIERS = {"subscription": 0, "free": 1, "api": 2}  # paid APIs only when the cheaper tiers cannot do the job


def eligible(cfg, role, *, data_class=None, builder_family=None, complexity=None, alive=None):
    """Every model the role may use for this task: subscriptions, then free, then paid APIs; config order within a tier."""
    if role not in cfg["roles"]:
        raise ConfigError(f"Unknown role: {role}")
    data_class = data_class or cfg["autonomy"]["default_data_class"]
    if data_class not in {"private", "external"}:
        raise ConfigError("Task data_class must be private or external")
    policy = cfg["roles"][role]
    if builder_family is None:
        builder_families = set()
    elif isinstance(builder_family, str):
        builder_families = {builder_family}
    elif isinstance(builder_family, (list, tuple, set)) and 0 < len(builder_family) <= 16 and all(isinstance(x, str) and 0 < len(x) <= 128 for x in builder_family):
        builder_families = set(builder_family)
    else:
        raise ConfigError("builder provider families must be a bounded text collection")
    aliases = (policy.get("complexity_routes") or {}).get(complexity, policy["models"])
    pool = [alias for alias in aliases if enabled(cfg, alias) and (alive is None or alive(alias))
            and not (data_class == "private" and cfg["models"][alias]["data_class"] != "private")
            and not (policy.get("independent_from_builder") and (not builder_families or cfg["models"][alias]["family"] in builder_families))]
    return sorted(pool, key=lambda alias: TIERS[cfg["models"][alias].get("billing", "api")])


def choose(cfg, role, *, data_class=None, builder_family=None, complexity=None, alive=None):
    pool = eligible(cfg, role, data_class=data_class, builder_family=builder_family, complexity=complexity, alive=alive)
    if not pool:
        raise ConfigError(f"No allowed route for role={role}, data_class={data_class}, independent_from={builder_family}")
    return pool[0]


_REACHABLE = {}


def reachable(cfg, alias, *, ttl=30):
    """Tailnet-hosted providers are optional: skipped while their host does not answer."""
    import ipaddress, socket, time
    from urllib.parse import urlsplit
    url = urlsplit(cfg["providers"][cfg["models"][alias]["provider"]]["api_base"])
    try:
        tailnet = ipaddress.ip_address(url.hostname) in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        tailnet = False
    if not tailnet:
        return True
    key, now = (url.hostname, url.port or 80), time.monotonic()
    if key not in _REACHABLE or now - _REACHABLE[key][1] > ttl:
        try:
            socket.create_connection(key, timeout=1.5).close()
            _REACHABLE[key] = (True, now)
        except OSError:  # an absent optional host is a routing fact, not an error
            _REACHABLE[key] = (False, now)
    return _REACHABLE[key][0]


def resolve_root(path):
    return Path(path).resolve().parent.parent
