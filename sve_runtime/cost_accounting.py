"""Typed task-cost attribution and Paperclip event projection."""
import datetime as dt
import math


def classify_task(cfg, ledger, task_id, *, expected_inference):
    costs = ledger.task_costs(task_id)
    if not costs:
        status = "BYPASS" if expected_inference else "ZERO_VERIFIED"
        return [{"task_id": task_id, "model": "unobserved" if expected_inference else "non-llm",
                 "provider": "unobserved" if expected_inference else "local", "billing": "unknown",
                 "status": status, "cost_usd": None if expected_inference else 0.0,
                 "budget_estimate_usd": 0.0, "input_tokens": 0, "output_tokens": 0}]
    out = []
    for cost in costs:
        model = cfg["models"].get(cost["model"])
        if model is None:
            status, actual, provider, billing = "UNPRICED", None, "unknown", "unknown"
        else:
            provider, billing = model["provider"], model.get("billing", "api")
            if billing in {"free", "subscription"}:
                status, actual = "ZERO_VERIFIED", 0.0
            elif cost["cost_usd"] > 0:
                status, actual = "PRICED", cost["cost_usd"]
            else:
                status, actual = "UNPRICED", None
        out.append({"task_id": task_id, "model": cost["model"], "provider": provider, "billing": billing,
                    "status": status, "cost_usd": actual, "budget_estimate_usd": cost["cost_usd"],
                    "input_tokens": cost["input_tokens"], "output_tokens": cost["output_tokens"]})
    return out


def paperclip_event(record, *, agent_id, issue_id=None, heartbeat_run_id=None):
    billing_type = {"api": "metered_api", "subscription": "subscription_included"}.get(record["billing"], "unknown")
    status = record["status"]
    body = {"agentId": agent_id, "provider": record["provider"],
            "biller": "SVE " + status + " (operator coefficients; not provider invoice)",
            "billingType": billing_type, "billingCode": f"sve:{status.lower()}:{record['task_id']}:{record['model']}",
            "costStatus": "reported" if status in {"PRICED", "ZERO_VERIFIED"} else "unpriced",
            "model": record["model"], "inputTokens": record["input_tokens"], "outputTokens": record["output_tokens"],
            "costCents": math.ceil(record["cost_usd"] * 100) if status == "PRICED" else 0,
            "occurredAt": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")}
    if issue_id:
        body["issueId"] = issue_id
    if heartbeat_run_id:
        body["heartbeatRunId"] = heartbeat_run_id
    return body
