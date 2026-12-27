"""Paperclip HTTP heartbeat → checked-out issue → SVE task → advisory callback."""
import json
import os
import re
import uuid
from pathlib import Path
import yaml
from .config import ConfigError
from .http import RemoteError, request
from .render import write
from .trace import packet_digest
from .cost_accounting import classify_task, paperclip_event
from .ledger import Ledger


HIVE_DOC = "hive-mission"


def request_human_review(req, issue_id, *, key, title, action, comment):
    interaction = req(f"/api/issues/{issue_id}/interactions", {
        "kind": "request_confirmation", "resolverPolicy": "human_only",
        "idempotencyKey": key, "title": title, "summary": action,
        "continuationPolicy": "wake_assignee",
        "payload": {"version": 1, "prompt": action,
                    "acceptLabel": "Action completed", "rejectLabel": "Cannot complete",
                    "rejectRequiresReason": True, "supersedeOnUserComment": False}}, "POST")
    req(f"/api/issues/{issue_id}", {"status": "in_review", "reviewInteractionId": interaction["id"], "comment": comment}, "PATCH")
    return interaction


def report_costs(req, cfg, ledger, *, company_id, agent_id, tasks, issue_id=None, heartbeat_run_id=None, reported=()):
    known, sent, errors, accounting = set(reported), [], [], []
    for task_id, expected_inference in tasks:
        for record in classify_task(cfg, ledger, task_id, expected_inference=expected_inference):
            body = paperclip_event(record, agent_id=agent_id, issue_id=issue_id, heartbeat_run_id=heartbeat_run_id)
            code = body["billingCode"]
            accounting.append({**record, "billing_code": code})
            if code in known:
                continue
            try:
                req(f"/api/companies/{company_id}/cost-events", body, "POST")
                sent.append(code)
            except RemoteError as error:
                errors.append({"billing_code": code, "http_status": error.status})
    return {"accounting": accounting, "sent": sent, "errors": errors,
            "complete": not errors and all(x["billing_code"] in known | set(sent) for x in accounting)}


def issue_data_class(cfg, issue):
    names = [x.get("name") if isinstance(x, dict) else x for x in issue.get("labels") or []]
    return "external" if "sve:external" in names else cfg["autonomy"]["default_data_class"]


def mission_summary(mission):
    stages = "; ".join(f"{x['id']}: " + ", ".join(m["ant"] for m in x["members"]) for x in mission["stages"])
    return f"{mission['name']} — {mission['ant_slots']} ant slots, budget ${mission['max_cost_usd']}, data {mission['data_class']}. Stages: {stages}"


def _list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for k in ("data", "items", "agents", "companies", "issues"):
            if isinstance(value.get(k), list):
                return value[k]
    raise ConfigError("Unexpected Paperclip list response")


def provision(cfg, root, *, token=None, dry_run=False):
    p = cfg["paperclip"]
    callback = p["callback_url"]
    ants = Path(root) / "config/ants.yaml"
    user = (yaml.safe_load(ants.read_text()).get("user_ants") or {}) if ants.exists() else {}
    for name in user:
        if not re.fullmatch(r"SVE-[a-z]+-[a-z0-9-]+-user", name) or name.split("-")[1] not in p["roles"]:
            raise ConfigError(f"{name}: expected SVE-<paperclip role>-<tag>-user")
    plan = {"company": p["company_name"], "roles": p["roles"], "adapter": "http", "callback_url": callback, "canonical_authority": "human_only", "user_agents": sorted(user)}
    if dry_run:
        return plan
    token = token or os.getenv("PAPERCLIP_BOARD_TOKEN")
    if not token:
        raise ConfigError("PAPERCLIP_BOARD_TOKEN required; create it after board login")
    api = p["host_url"].rstrip("/")
    def req(path, body=None, method="GET"):
        return request(api + path, token, body, method=method, timeout=30)
    companies = _list(req("/api/companies"))
    found = [x for x in companies if (x["id"] == p["company_id"] if p["company_id"] else x["name"] == p["company_name"])]
    if len(found) > 1:
        raise ConfigError("Company name ambiguous; set company_id")
    if p["company_id"] and not found:
        raise ConfigError("Configured Paperclip company_id not accessible")
    company = found[0] if found else req("/api/companies", {"name": p["company_name"], "description": "SVE research-to-software foundry: evidence gates and human canonical authority"}, "POST")
    company_id = company["id"]
    existing = _list(req(f"/api/companies/{company_id}/agents"))
    path = Path(root) / "runtime/paperclip/agents.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    saved = {"company_id": company_id, "agents": {}}
    for role in p["roles"]:
        name = "SVE-" + role
        candidates = [x for x in existing if x["name"] == name]
        if len(candidates) > 1:
            raise ConfigError(f"Ambiguous agent: {name}")
        body = {"name": name, "role": "general", "title": role, "capabilities": "SVE advisory " + role, "adapterType": "http", "adapterConfig": {"url": callback, "method": "POST", "headers": {"Authorization": "Bearer " + os.environ["COLONY_INTEGRATION_TOKEN"]}, "payloadTemplate": {"sveRole": role}, "timeoutMs": p["heartbeat_timeout_seconds"] * 1000}, "runtimeConfig": {"heartbeat": {"enabled": True, "intervalSec": p["heartbeat_seconds"], "wakeOnAssignment": True}}, "budgetMonthlyCents": round(p["agent_monthly_budget_usd"] * 100), "metadata": {"sveRole": role, "sveVersion": "1.2.0"}}
        if candidates:
            agent = candidates[0]
            if (agent.get("metadata") or {}).get("sveRole") != role:
                raise ConfigError(f"Existing {name} is not managed by this integration")
            if agent.get("status") == "running":
                raise ConfigError(f"Agent {name} is busy; retry provisioning after completion")
            agent = req(f"/api/agents/{agent['id']}", body, "PATCH")
        else:
            agent = req(f"/api/companies/{company_id}/agents", body, "POST")
        id_ = agent["id"]
        old_agent = (old.get("agents") or {}).get(id_)
        if old_agent:
            key = old_agent["api_key"]
        else:
            key_body = req(f"/api/agents/{id_}/keys", {"name": "sve-integration-v1.1"}, "POST")
            key = key_body.get("token") or key_body.get("key")
            if not isinstance(key, str):
                raise ConfigError("Paperclip did not return the one-time agent token")
        saved["agents"][id_] = {"role": role, "api_key": key}
        # Checkpoint after every mutation so retries do not duplicate one-time keys.
        write(path, json.dumps(saved, indent=2) + "\n")
    existing = _list(req(f"/api/companies/{company_id}/agents"))
    for name, spec in user.items():
        role = name.split("-")[1]
        body = {"name": name, "role": "general", "title": role + " (subscription)", "capabilities": "SVE subscription " + role, "adapterType": spec["adapter"], "adapterConfig": {"cwd": "/paperclip/workspaces/" + name, "instructionsFilePath": "/sve/labor_rules.md", **({"model": spec["model"]} if spec.get("model") else {}), **({"env": spec["env"]} if spec.get("env") else {})}, "runtimeConfig": {"heartbeat": {"enabled": True, "intervalSec": p["heartbeat_seconds"], "wakeOnAssignment": True}}, "metadata": {"sveRole": role, "sveTwin": "SVE-" + role}}
        match = [x for x in existing if x["name"] == name]
        if match and (match[0].get("metadata") or {}).get("sveTwin") != "SVE-" + role:
            raise ConfigError(f"Existing {name} is not managed by this integration")
        req(f"/api/agents/{match[0]['id']}", body, "PATCH") if match else req(f"/api/companies/{company_id}/agents", body, "POST")
    return {**plan, "company_id": company_id, "agents": len(saved["agents"]), "keys_saved": True}


class Bridge:
    def __init__(self, cfg, root, ledger, worker, state=None):
        self.cfg, self.root, self.ledger, self.worker, self.state = cfg, Path(root), ledger, worker, state

    def registry(self):
        path = self.root / "runtime/paperclip/agents.json"
        return json.loads(path.read_text())

    def validate(self, payload):
        if not isinstance(payload, dict) or not payload.get("runId") or not payload.get("agentId"):
            raise ConfigError("Heartbeat needs runId and agentId")
        for key in ("runId", "agentId"):
            try:
                uuid.UUID(payload[key])
            except (ValueError, TypeError, AttributeError):
                raise ConfigError("Paperclip identifiers must be UUIDs") from None
        reg = self.registry()
        agent = reg.get("agents", {}).get(payload["agentId"])
        if not agent or agent["role"] not in self.cfg["paperclip"]["roles"]:
            raise ConfigError("Unregistered Paperclip agent; run paperclip-provision")
        if payload.get("sveRole", agent["role"]) != agent["role"]:
            raise ConfigError("Heartbeat role does not match registered agent")
        if not isinstance(payload.get("context", {}), dict):
            raise ConfigError("Heartbeat context must be an object")
        return reg, agent

    def run_hive(self, issue, req):
        """Issue -> LLM-translated Hive mission document -> human-only confirmation card -> mission (unauthorized until the host verifies)."""
        from .hive import Hive, digest, parse_spec
        hive, iid = Hive(self.cfg, self.root, state=self.state, internal=True), issue["id"]
        if hive.by_source(iid):
            return {"status": "running"}
        cards = [x for x in _list(req(f"/api/issues/{iid}/interactions")) if str(x.get("idempotencyKey", "")).startswith(f"sve-hive:{iid}:")]
        revisions = _list(req(f"/api/issues/{iid}/documents/{HIVE_DOC}/revisions")) if any(x.get("key") == HIVE_DOC for x in _list(req(f"/api/issues/{iid}/documents"))) else []
        accepted = [x for x in cards if x["status"] == "accepted" and x.get("resolvedByUserId")]
        if accepted:
            card = accepted[-1]
            body = next(x["body"] for x in revisions if x["id"] == card["payload"]["target"]["revisionId"])
            spec = {**parse_spec(body), "data_class": issue_data_class(self.cfg, issue)}
            mission = hive.create(spec, source={"paperclip_issue": iid, "interaction": card["id"], "revision": card["payload"]["target"]["revisionId"], "spec_digest": digest(spec)})
            req(f"/api/issues/{iid}/comments", {"body": f"SVE Hive mission `{mission['id']}` created from the accepted plan: {mission_summary(mission)}. It starts once the colony host verifies your confirmation; progress and the verified candidate follow here."}, "POST")
            return {"status": "created", "mission": mission["id"]}
        if any(x["status"] == "pending" for x in cards):
            return {"status": "awaiting_confirmation"}
        latest = max(revisions, key=lambda x: x.get("revisionNumber", 0), default=None)
        if latest and latest.get("createdByUserId"):
            text = latest["body"]  # the human edited the plan: confirm their version as written
        else:
            text = self.translate(issue, [x.get("result") for x in cards if x["status"] == "rejected"])
        spec = {**parse_spec(text), "data_class": issue_data_class(self.cfg, issue)}
        mission = hive.build(spec)
        body = "```yaml\n" + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True) + "```\n"
        doc = req(f"/api/issues/{iid}/documents/{HIVE_DOC}", {"title": "SVE Hive mission", "format": "markdown", "body": body,
                  **({"baseRevisionId": latest["id"]} if latest else {})}, "PUT")
        revision = doc["latestRevisionId"]
        req(f"/api/issues/{iid}/interactions", {"kind": "request_confirmation", "resolverPolicy": "human_only", "idempotencyKey": f"sve-hive:{iid}:{revision}",
            "title": "Start SVE Hive mission", "summary": mission_summary(mission), "continuationPolicy": "wake_assignee",
            "payload": {"version": 1, "prompt": "Start this mission with these ants and budget?", "acceptLabel": "Start mission", "rejectLabel": "Request changes",
                        "rejectRequiresReason": True, "rejectReasonLabel": "What should change?", "supersedeOnUserComment": True,
                        "detailsMarkdown": "Edit the `hive-mission` document to change the plan, or request changes and mention @SVE-hive to redraft.",
                        "target": {"type": "issue_document", "issueId": iid, "key": HIVE_DOC, "revisionId": revision}}}, "POST")
        return {"status": "drafted", "revision": revision}

    def translate(self, issue, rejections):
        from .config import choose
        from .hive import AntRegistry, translator_prompt
        alias = choose(self.cfg, "hive", data_class=issue_data_class(self.cfg, issue))
        system = translator_prompt(AntRegistry(self.root / "config/ants.yaml", self.cfg), self.cfg)
        user = {"title": issue["title"], "description": issue.get("description") or "", "project": (issue.get("project") or {}).get("name"), "requested_changes": rejections}
        response = self.worker.gateway.complete(os.environ["GATEWAY_CLIENT_TOKEN"], {"model": alias, "max_tokens": 4000, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]}, task_id="hive-draft:" + issue["id"])
        return response["choices"][0]["message"].get("content") or ""

    def submit(self, payload):
        self.validate(payload)
        # Context contains volatile values on some adapters; duplicate run payloads
        # must still match exactly rather than silently changing previously queued work.
        return self.ledger.submit(payload["runId"], payload)

    def run(self, job):
        payload = job["payload"]
        reg, agent = self.validate(payload)
        api = self.cfg["paperclip"]["internal_url"].rstrip("/")
        headers = {"X-Paperclip-Run-Id": payload["runId"]}
        def req(path, body=None, method="GET"):
            return request(api + path, agent["api_key"], body, method=method, headers=headers, timeout=30)
        context = payload.get("context") or {}
        issue_id = context.get("issueId") or context.get("taskId") or (context.get("paperclipIssue") or {}).get("id")
        if not issue_id:
            issues = _list(req(f"/api/companies/{reg['company_id']}/issues?assigneeAgentId={payload['agentId']}&status=todo,in_progress"))
            issues = [x for x in issues if x.get("assigneeAgentId") == payload["agentId"] and x.get("status") in {"todo", "in_progress"}]
            if not issues:
                return {"status": "idle", "reason": "No assigned issues"}
            issue_id = issues[0]["id"]
        try:
            uuid.UUID(issue_id)
        except (ValueError, TypeError):
            raise ConfigError("Heartbeat issueId must be a UUID") from None
        issue = req(f"/api/issues/{issue_id}")
        if issue.get("companyId") != reg["company_id"] or issue.get("assigneeAgentId") != payload["agentId"]:
            raise ConfigError("Issue is outside agent assignment/company")
        if issue["status"] not in {"backlog", "todo", "in_progress"}:
            return {"status": "idle", "reason": "Issue is awaiting review or terminal"}
        try:
            req(f"/api/issues/{issue_id}/checkout", {"agentId": payload["agentId"], "expectedStatuses": ["backlog", "todo", "in_progress"]}, "POST")
        except RemoteError as e:
            if e.status == 409:
                return {"status": "conflict", "reason": "Another run owns issue; no work executed"}
            raise
        role = agent["role"]
        if role == "hive":
            return self.run_hive(issue, req)
        task_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "sve-paperclip:" + issue_id + ":" + payload["runId"]))
        # Work in Paperclip is private unless the operator explicitly labels it.
        labels = issue.get("labels") or []
        label_names = [x.get("name") if isinstance(x, dict) else x for x in labels]
        data_class = "external" if "sve:external" in label_names else self.cfg["autonomy"]["default_data_class"]
        packet = {"id": task_id, "kind": "paperclip-" + role, "role": role, "objective": issue["title"], "priority": 0, "complexity": "normal", "risk": "medium", "max_cost_usd": self.cfg["roles"][role]["max_cost_usd"], "payload": {"external_queue": "paperclip", "paperclip_issue_id": issue_id, "paperclip_run_id": payload["runId"], "description": issue.get("description", ""), "data_class": data_class, "allow_task_spawn": False}}
        food_marker = re.search(r'(?m)^SVE_FOOD_REFS:\s*([^\n]+)$', issue.get('description') or '')
        if food_marker:
            refs = [x.strip() for x in food_marker.group(1).split(',')]
            if not refs or len(refs) > 64 or any(not re.fullmatch('[0-9a-f]{64}', x) for x in refs) or len(set(refs)) != len(refs):
                raise ConfigError('SVE_FOOD_REFS requires 1..64 distinct material envelope hashes')
            packet['payload']['food_refs'] = refs
        source_marker = re.search(r"(?m)^SVE_SOURCE_TASK_ID:\s*([0-9a-fA-F-]{36})\s*$", issue.get("description") or "")
        if source_marker:
            source_id = str(uuid.UUID(source_marker.group(1)))
            source = self.worker.colony("/v1/tasks/" + source_id)
            source_result = source.get("result") or {}
            source_payload = source.get("payload") or {}
            packet["payload"].update(source_task_id=source_id, source_candidate=source_result, builder_provider_family=source_result.get("provider_family") or source_payload.get("builder_provider_family"), source_refs=[source_result["result_artifact_sha256"]] if source_result.get("result_artifact_sha256") else [])
            if source_payload.get('food_refs'):
                packet['payload']['food_refs'] = list(dict.fromkeys(packet['payload'].get('food_refs', []) + source_payload['food_refs']))
            # A Paperclip label cannot reclassify a linked private source.
            if source_payload.get("data_class", self.cfg["autonomy"]["default_data_class"]) == "private":
                packet["payload"]["data_class"] = "private"
        traces = getattr(self.worker, "traces", None)
        if getattr(self.worker, 'food', None):
            self.worker.food.prepare_packet(packet)
        if self.cfg["tfw"]["enabled"]:
            if traces is None:
                raise ConfigError("TFW store required for Paperclip execution")
            key = "paperclip:" + issue_id + ":" + role
            trace = traces.by_external(key)
            if trace is None:
                plan = {"owner": self.cfg["tfw"]["default_owner"],
                        "value": "Produce a sourced, bounded " + role + " proposal for the assigned Paperclip issue",
                        "constraints": ["Advisory output only", "Canonical sources remain read-only", "No irreversible external actions"],
                        "acceptance_criteria": ["Human checks the proposal against the issue objective", "Required SVE gates have subject-bound artifacts before acceptance"],
                        "verification_plan": ["Report checks actually executed; leave missing evidence explicit", "Human attaches actual environment evidence when required"],
                        "stop_conditions": ["Budget ceiling", "Scope changes", "Missing source or conflicting requirement"],
                        "sources": packet["payload"].get("source_refs", []),
                        "unknowns": ["Value and acceptance criteria were inferred from an untrusted issue; the owner must confirm or amend before approval"]}
                trace = traces.create(plan, packet, external_key=key)
            unchanged = packet_digest(packet, external=True) == packet_digest(trace["packet"], external=True)
            if not unchanged or not trace["plan_approved"] or trace["lifecycle"] != "TS_DRAFT":
                reason = "issue/linked source changed; create a new bounded issue" if not unchanged else "owner plan approval required" if not trace["plan_approved"] else "candidate already started/returned; review or recover its trace"
                action = "Resolve SVE × TFW hold for trace " + trace["id"] + ": " + reason + ". Confirm only after the human-authorized action is complete."
                interaction = request_human_review(req, issue_id, key="sve-tfw:" + trace["id"] + ":" + str(uuid.uuid5(uuid.NAMESPACE_URL, reason)),
                                                   title="Resolve SVE × TFW hold", action=action,
                                                   comment="SVE × TFW v1: " + reason + ". Trace: " + trace["id"] + ". No model execution performed.")
                return {"status": "blocked", "trace_id": trace["id"], "reason": reason, "interaction_id": interaction["id"]}
            packet = trace["packet"]
            task_id = trace["task_id"]
        self.worker.colony("/v1/tasks", packet, "POST")
        task = self.worker.lease(task_id)
        if not task:
            raise ConfigError("SVE task could not be leased; inspect state before retry")
        outcome, result = self.worker.run_task(task)
        sha = result["result_artifact_sha256"]
        cost_report = {"accounting": [], "sent": [], "errors": []}
        if self.cfg["paperclip"].get("report_estimated_costs"):
            cost_report = report_costs(req, self.cfg, self.ledger, company_id=reg["company_id"], agent_id=payload["agentId"], issue_id=issue_id,
                                       heartbeat_run_id=payload["runId"], tasks=[(task_id, self.cfg["roles"][role]["runtime"] != "wasm")])
        comment = f"SVE v1.1: {outcome}.\n\nTask: {task_id}\nArtifact SHA-256: {sha}\n\n" + str(result.get("proposal") or result.get("message") or result.get("policy_recommendation", "Review packet attached"))[:6000] + "\n\nAdvisory result. Executable/statistical gates and human approval are required for canonical promotion."
        trace_id = (packet.get("payload") or {}).get("tfw_trace_id")
        if outcome == "quarantine":
            action = "Review quarantined SVE task " + task_id + " and artifact " + sha + ". Confirm only after the human review is complete."
            interaction = request_human_review(req, issue_id, key="sve-quarantine:" + task_id,
                                               title="Review quarantined SVE candidate", action=action, comment=comment)
        else:
            action = "Review SVE task " + task_id + ", artifact " + sha + ", trace " + (trace_id or "none") + ". Confirm only after the human review is complete."
            interaction = request_human_review(req, issue_id, key="sve-candidate:" + task_id + ":" + sha,
                                               title="Review SVE candidate", action=action, comment=comment)
        return {"status": outcome, "task_id": task_id, "trace_id": trace_id, "artifact_sha256": sha, "issue_id": issue_id, "interaction_id": interaction["id"], "cost_accounting": cost_report["accounting"], "cost_report_errors": cost_report["errors"], "estimated_cost_report_errors": cost_report["errors"]}


def hive_report(mission):
    stage = mission["stages"][mission["current_stage"]]
    lines = [f"SVE Hive `{mission['id']}`: **{mission['status']}** at stage `{stage['id']}`."]
    for member in stage["members"] + stage["tails"]:
        result = member.get("result") or {}
        protocol = result.get("protocol") or {}
        lines.append(f"- {member['ant']}: {protocol.get('conclusion') or result.get('protocol_error') or result.get('status')} (artifact `{result.get('artifact')}`)")
        for key in ("verification_steps", "unchecked"):
            if protocol.get(key):
                lines.append(f"  - {key}: " + "; ".join(protocol[key][:3]))
    if mission.get("reframes"):
        lines.append("Task reframe suggestions: " + " | ".join(f"{x['ant']}: {'; '.join(x['items'])}" for x in mission["reframes"]))
    lines.append("candidate_ready is not acceptance: inspect the artifacts, then accept or reject.")
    return "\n".join(lines)


def hive_autopilot(cfg, root):
    """Host side (holds the human token): verify each Paperclip mission's human-only confirmation, step it, report back."""
    from .hive import Hive, digest, parse_spec
    api, token = cfg["paperclip"]["host_url"].rstrip("/"), os.environ["PAPERCLIP_BOARD_TOKEN"]
    def req(path, body=None, method="GET"):
        return request(api + path, token, body, method=method, timeout=30)
    hive, report = Hive(cfg, root), []
    registry = json.loads((Path(root) / "runtime/paperclip/agents.json").read_text())
    hive_agents = [agent_id for agent_id, value in registry["agents"].items() if value["role"] == "hive"]
    if len(hive_agents) != 1:
        raise ConfigError("Paperclip cost attribution requires exactly one managed hive agent")
    hive_agent = hive_agents[0]
    state = Path(cfg["deployment"]["state_dir"])
    state = state if state.is_absolute() else Path(root) / state
    ledger = Ledger(state / "runtime.sqlite3", cfg["budgets"])
    for item in hive.list():
        mission = hive.get(item["id"])
        source, iid = mission.get("source") or {}, (mission.get("source") or {}).get("paperclip_issue")
        if cfg["paperclip"].get("report_estimated_costs"):
            tasks = [(member["task_id"], hive.ants.get(member["class"])["runtime"] != "wasm")
                     for stage in mission["stages"] for member in stage["members"] + stage["tails"] if member.get("result")]
            if tasks:
                cost_report = report_costs(req, cfg, ledger, company_id=registry["company_id"], agent_id=hive_agent,
                                           issue_id=iid, tasks=tasks, reported=mission.get("reported_cost_codes", []))
                codes = list(dict.fromkeys(mission.get("reported_cost_codes", []) + cost_report["sent"]))
                counts = {status: sum(x["status"] == status for x in cost_report["accounting"])
                          for status in ("PRICED", "UNPRICED", "BYPASS", "ZERO_VERIFIED")}
                complete = mission["status"] in {"candidate_ready", "blocked"} and cost_report["complete"]
                changed = (codes != mission.get("reported_cost_codes", []) or counts != mission.get("cost_accounting")
                           or cost_report["errors"] != mission.get("cost_report_errors", []) or complete != mission.get("costs_reported", False))
                if changed:
                    mission = hive._mutate(mission["id"], "paperclip_costs_reported",
                                           {"issue": iid, "counts": counts, "errors": cost_report["errors"]},
                                           lambda m: m.update(reported_cost_codes=codes, costs_reported=complete,
                                                              cost_accounting=counts, cost_report_errors=cost_report["errors"]))
        if not iid:
            continue
        if mission.get("reported"):
            continue
        if not mission["authorized"]:
            issue = req(f"/api/issues/{iid}")
            card = next((x for x in _list(req(f"/api/issues/{iid}/interactions")) if x["id"] == source["interaction"]), {})
            revision = next((x for x in _list(req(f"/api/issues/{iid}/documents/{HIVE_DOC}/revisions")) if x["id"] == source["revision"]), None)
            verified = (card.get("status") == "accepted" and card.get("resolvedByUserId") and card["payload"]["target"]["revisionId"] == source["revision"]
                        and revision is not None and digest({**parse_spec(revision["body"]), "data_class": issue_data_class(cfg, issue)}) == source["spec_digest"])
            if not verified:
                mission = hive._mutate(mission["id"], "human_confirmation_mismatch", {"interaction": source["interaction"]}, lambda m: m.update(status="blocked"))
            else:
                mission = hive._mutate(mission["id"], "human_confirmation_verified", {"interaction": card["id"], "user": card["resolvedByUserId"]}, lambda m: m.update(authorized=True))
                req(f"/api/issues/{iid}/comments", {"body": f"SVE Hive `{mission['id']}`: your confirmation is verified; the anthill is working."}, "POST")
        if mission["status"] == "active":
            mission = hive.step(mission["id"])
        if mission["status"] in {"candidate_ready", "blocked"}:
            req(f"/api/issues/{iid}", {"status": "in_review" if mission["status"] == "candidate_ready" else "blocked", "comment": hive_report(mission)}, "PATCH")
            mission = hive._mutate(mission["id"], "reported_to_paperclip", {"issue": iid}, lambda m: m.update(reported=True))
        report.append({"mission": mission["id"], "issue": iid, "status": mission["status"], "stage": mission["current_stage"]})
    return report
