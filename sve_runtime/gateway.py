"""Budgeted OpenAI-compatible gateway in front of LiteLLM."""
import json
import os
import secrets
import threading
import time
from .config import ConfigError, enabled
from .http import RemoteError, request


class Gateway:
    def __init__(self, cfg, ledger):
        self.cfg, self.ledger = cfg, ledger
        self.slots = threading.BoundedSemaphore(cfg["gateway"]["max_concurrency"])
        self.food_bindings = {}
        self.food_lock = threading.RLock()
        self.keys = {os.environ["GATEWAY_CLIENT_TOKEN"]: ("worker", None)}
        for name, inst in cfg["hermes"]["instances"].items():
            aliases = set()
            for role in cfg["roles"].values():
                if role.get("instance") == name:
                    aliases.update(role["models"])
            self.keys[os.environ[inst["gateway_key_env"]]] = ("hermes:" + name, aliases)

    def identity(self, token):
        for key, identity in self.keys.items():
            if secrets.compare_digest(token, key):
                return identity
        raise RemoteError(401, "Invalid gateway credential")

    def lane(self, token, scope):
        """In-process worker lanes refine the worker identity into their own budget scope."""
        base, allowed = self.identity(token)
        if scope is None:
            return base, allowed
        if base != "worker" or not scope.startswith("worker:"):
            raise RemoteError(403, "Only worker lanes may refine their scope")
        return scope, allowed

    def complete(self, token, body, *, task_id=None, scope=None):
        scope, _ = self.lane(token, scope)
        with self.food_lock:
            session = self.food_bindings.get(scope)
        if session:
            binding = self.ledger.binding(scope)
            if not binding or binding['task_id'] != session.task_id:
                raise RemoteError(403, 'Food access requires its active approved task binding')
            return session.complete(lambda t, b, task_id=None: self._complete_once(t, b, task_id=task_id, scope=scope), token, body, task_id)
        return self._complete_once(token, body, task_id=task_id, scope=scope)

    def bind_food(self, scope, task_id, grant, initial_bytes=0):
        from .food_agent import FoodSession
        with self.food_lock:
            if scope in self.food_bindings:
                raise ConfigError('Hermes food scope already belongs to an active task')
            self.food_bindings[scope] = FoodSession(task_id, grant, self.cfg['digestion']['agent'], initial_bytes)

    def unbind_food(self, scope, task_id):
        with self.food_lock:
            session = self.food_bindings.get(scope)
            if session and session.task_id == task_id:
                del self.food_bindings[scope]
                return session.receipts()

    def _complete_once(self, token, body, *, task_id=None, scope=None):
        scope, allowed = self.lane(token, scope if scope and scope.startswith("worker:") else None)
        binding = self.ledger.binding(scope)
        if scope.startswith("hermes:") and not binding:
            raise RemoteError(403, "Hermes inference requires an active Colony task")
        alias = body.get("model", "")
        if allowed is not None and alias not in allowed:
            raise RemoteError(403, "Model is outside the instance role")
        if not enabled(self.cfg, alias):
            raise RemoteError(400, "Unknown or disabled model alias")
        m = self.cfg["models"][alias]
        privacy = (binding or {}).get("data_class", self.cfg["autonomy"]["default_data_class"])
        # Authenticated workers explicitly declare external tasks using an active binding.
        if privacy == "private" and m["data_class"] != "private":
            raise RemoteError(403, "Private task cannot use an external model")
        task = (binding or {}).get("task_id") or task_id or ("interactive:" + time.strftime("%Y-%m-%d", time.gmtime()))
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            raise RemoteError(400, "messages must be a nonempty array")
        size = len(json.dumps({"messages": messages, "tools": body.get("tools", [])}, ensure_ascii=False).encode())
        g = self.cfg["gateway"]
        if size > g["max_input_bytes"]:
            raise RemoteError(413, "Inference context exceeds configured byte limit")
        max_tokens = body.get("max_completion_tokens", body.get("max_tokens", g["max_output_tokens"]))
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= g["max_output_tokens"]:
            raise RemoteError(400, "Output token limit is outside configured range")
        # Rough admission estimate only. The inference backend enforces its real
        # tokenizer/context capacity; budget accounting below still uses byte upper bounds.
        if (size + 2) // 3 + max_tokens > m["context_tokens"]:
            raise RemoteError(413, "Estimated context exceeds model capacity")
        # UTF-8 byte count is a deliberately conservative upper token bound.
        reserve = (size * m["input_usd_per_million"] + max_tokens * m["output_usd_per_million"]) / 1e6
        if not self.slots.acquire(blocking=False):
            raise RemoteError(429, "Gateway concurrency limit reached")
        payload = dict(body)
        payload["stream"] = False  # buffered SSE is emitted by the HTTP server
        payload.pop("stream_options", None)
        # Do not forward conflicting token controls from a client.
        if "max_completion_tokens" in payload:
            payload.pop("max_tokens", None)
        else:
            payload["max_tokens"] = max_tokens
        try:
            for attempt in range(g["retries"] + 1):
                call = self.ledger.reserve(task=task, scope=scope, model=alias, amount=reserve, cap=(binding or {}).get("cap"))
                try:
                    ans = request(g["upstream_url"].rstrip("/") + "/v1/chat/completions", os.environ["LITELLM_MASTER_KEY"], payload, method="POST", timeout=g["request_timeout_seconds"])
                except RemoteError as e:
                    self.ledger.settle(call, rejected=e.status in {400, 401, 403, 404, 422, 429})
                    if e.status == 429 and attempt < g["retries"]:
                        time.sleep(min(g["retry_delay_seconds"] * (2 ** attempt), 10))
                        continue
                    raise
                except Exception:
                    self.ledger.settle(call)  # uncertain billing is retained
                    raise
                if not isinstance(ans, dict):
                    self.ledger.settle(call)
                    raise RemoteError(502, "Upstream returned invalid completion shape")
                usage = ans.get("usage") or {}
                if not isinstance(usage, dict):
                    usage = {}
                inp, out = usage.get("prompt_tokens"), usage.get("completion_tokens")
                cost = None
                if isinstance(inp, int) and isinstance(out, int) and not isinstance(inp, bool) and not isinstance(out, bool) and inp >= 0 and out >= 0:
                    cost = (inp * m["input_usd_per_million"] + out * m["output_usd_per_million"]) / 1e6
                # Keep only validated counters; malformed provider usage cannot
                # strand a reservation or crash later Paperclip cost reporting.
                counters = {"prompt_tokens": inp, "completion_tokens": out} if cost is not None else {}
                self.ledger.settle(call, cost, counters)
                choices = ans.get("choices")
                if not isinstance(choices, list) or not choices or any(not isinstance(c, dict) or not isinstance(c.get("message"), dict) for c in choices):
                    raise RemoteError(502, "Upstream returned invalid choices")
                ans["model"] = alias
                return ans
        finally:
            self.slots.release()
