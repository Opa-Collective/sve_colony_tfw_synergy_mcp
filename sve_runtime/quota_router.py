"""Subscription-first routing: a `SVE-<role>-*-user` agent works until its quota window
reaches the threshold, then pauses and hands its not-yet-started issues to its API twin
`SVE-<role>`. Only agents paused here are resumed after the window resets."""
import json
from pathlib import Path
from .config import ConfigError
from .paperclip import _list

QUOTA_PROVIDER = {"claude_local": "anthropic", "codex_local": "openai"}


def route(req, company_id, state_path, threshold=80):
    used = {q["provider"]: max([w["usedPercent"] for w in q["windows"] if w.get("usedPercent") is not None], default=0)
            for q in req(f"/api/companies/{company_id}/costs/quota-windows") if q.get("ok")}
    agents = _list(req(f"/api/companies/{company_id}/agents"))
    state = Path(state_path)
    paused = set(json.loads(state.read_text())) if state.exists() else set()
    actions = []
    for a in agents:
        provider = QUOTA_PROVIDER.get(a.get("adapterType"))
        if not provider or not a["name"].endswith("-user") or provider not in used:
            continue
        twin = next((x for x in agents if x.get("adapterType") == "http" and a["name"].startswith(x["name"] + "-")), None)
        if twin is None:
            raise ConfigError("No API twin for " + a["name"])
        if used[provider] >= threshold and a.get("status") != "paused":
            req(f"/api/agents/{a['id']}/pause", {}, "POST")
            issues = _list(req(f"/api/companies/{company_id}/issues?assigneeAgentId={a['id']}&status=backlog,todo"))
            for issue in issues:
                req(f"/api/issues/{issue['id']}", {"assigneeAgentId": twin["id"]}, "PATCH")
            paused.add(a["id"])
            actions.append({"agent": a["name"], "action": "paused", "used_percent": used[provider], "handed_to": twin["name"], "issues": len(issues)})
        elif used[provider] < threshold and a["id"] in paused:
            req(f"/api/agents/{a['id']}/resume", {}, "POST")
            paused.discard(a["id"])
            actions.append({"agent": a["name"], "action": "resumed", "used_percent": used[provider]})
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(sorted(paused)))
    return {"used_percent": used, "threshold": threshold, "actions": actions}
