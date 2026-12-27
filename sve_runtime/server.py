"""HTTP gateway and synchronous Paperclip callbacks with durable worker queue."""
import json
import base64
import hashlib
import os
import secrets
import signal
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .config import ConfigError, enabled, load, load_env
from .gateway import Gateway
from .http import RemoteError
from .ledger import BudgetError, Ledger
from .paperclip import Bridge
from .worker import Worker
from .trace import TraceService, TraceStore
from .materials import Materials
from .sle import Cell
from .food import Food


class Application:
    def __init__(self, cfg, root, state_dir):
        self.cfg, self.root = cfg, Path(root)
        self.ledger = Ledger(Path(state_dir) / "runtime.sqlite3", cfg["budgets"])
        self.ledger.recover()
        self.gateway = Gateway(cfg, self.ledger)
        self.traces = TraceStore(Path(state_dir) / "traces", cfg) if cfg["tfw"]["enabled"] else None
        self.materials = Materials(Path(state_dir) / 'materials', cfg) if cfg['materials']['enabled'] else None
        if cfg['digestion']['enabled'] and cfg['digestion']['role'] != 'primary':
            raise ConfigError('A food replica must run food-mcp only, never the integration/SLE writer')
        self.food = Food(self.materials, cfg) if cfg['digestion']['enabled'] else None
        if self.traces:
            self.traces.food = self.food
        self.cell = Cell(self.traces, self.materials, cfg) if cfg['sle']['enabled'] else None
        self.worker = Worker(cfg, self.ledger, self.gateway, self.traces, self.materials, self.cell, self.food)
        self.trace_service = TraceService(self.traces, self.worker, self.cell) if self.traces else None
        self.bridge = Bridge(cfg, root, self.ledger, self.worker, state=state_dir)
        self.stop = threading.Event()

    def reconcile_anthill(self):
        """Record anthill (fleet) results: the same approval/plan/config/packet checks a local start applies."""
        for trace in self.traces.approved_unstarted("anthill"):
            task = self.worker.colony("/v1/tasks/" + trace["task_id"])
            if task.get("status") in {"completed", "quarantined", "needs_human", "cancelled"} and (task.get("result") or {}).get("result_artifact_sha256"):
                self.traces.start(task, task["result"].get("house", "fleet"))
                self.traces.finish(task, task["result"])

    def start_worker(self):
        # Ant lanes are I/O-bound API callers; half the gateway slots stay free for nested Hermes/food calls.
        lanes = [self.worker] + [Worker(self.cfg, self.ledger, self.gateway, self.traces, self.materials, self.cell, self.food)
                                 for _ in range(max(1, self.cfg["gateway"]["max_concurrency"] // 2) - 1)]
        def loop(worker, primary):
            while not self.stop.is_set():
                try:
                    job = self.ledger.claim_job() if primary else None
                    if job:
                        try:
                            result = self.bridge.run(job)
                            self.ledger.finish_job(job["id"], "finished", result)
                        except Exception as e:
                            msg = str(e) if isinstance(e, (ConfigError, RemoteError, BudgetError)) else "Worker failed; inspect state before retry"
                            self.ledger.finish_job(job["id"], "failed", {"error_type": type(e).__name__, "message": msg})
                    else:
                        if primary and self.cell and self.cfg['effects']['auto_dispatch']:
                            effect = next((e for e in reversed(self.cell.effects()) if e['state'] == 'queued'), None)
                            if effect:
                                self.cell.dispatch(effect['id'], 'configured-cell-dispatcher')
                        task = worker.lease()
                        if task:
                            worker.run_task(task)
                        else:
                            if primary and self.traces is not None:
                                self.reconcile_anthill()
                            self.stop.wait(self.cfg["colony"]["poll_seconds"])
                except Exception as e:
                    # No prompts, provider responses, API keys or raw error URLs in logs.
                    print(json.dumps({"event": "worker_retry", "lane": worker.worker_id, "error_type": type(e).__name__}), flush=True)
                    self.stop.wait(self.cfg["colony"]["poll_seconds"])
        threads = [threading.Thread(target=loop, args=(w, i == 0), name=f"sve-worker-{i}", daemon=True) for i, w in enumerate(lanes)]
        for thread in threads:
            thread.start()
        return threads


def handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "SVE/1.2.0"

        def log_message(self, *_):
            pass

        def reply(self, status, value):
            raw = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def token(self):
            return self.headers.get("Authorization", "").removeprefix("Bearer ")

        def admin(self):
            if not secrets.compare_digest(self.token(), os.environ["COLONY_INTEGRATION_TOKEN"]):
                raise RemoteError(401, "Invalid integration credential")

        def human(self):
            token = self.token()
            wanted = os.environ.get("TFW_HUMAN_TOKEN_SHA256", "")
            if not wanted or not secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), wanted):
                raise RemoteError(403, "Human operator credential required")
            if app.trace_service is None:
                raise RemoteError(409, "TFW integration is disabled")
            return token

        def body(self, limit=None):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise RemoteError(400, "Invalid content length") from None
            if self.headers.get("Transfer-Encoding"):
                raise RemoteError(400, "Chunked request bodies unsupported")
            if length <= 0 or length > (limit or app.cfg["gateway"]["max_request_bytes"]):
                raise RemoteError(413, "Request exceeds body limit")
            self.connection.settimeout(30)
            try:
                value = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeDecodeError):
                raise RemoteError(400, "Invalid JSON") from None
            if not isinstance(value, dict):
                raise RemoteError(400, "Expected JSON object")
            return value

        def do_HEAD(self):
            self.send_response(200 if self.path in {"/healthz", "/paperclip/heartbeat"} else 404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            try:
                if self.path == "/healthz":
                    return self.reply(200, {"ok": True, "service": "sve-integration", "version": "1.2.0"})
                if self.path == "/v1/models":
                    scope, allowed = app.gateway.identity(self.token())
                    aliases = [x for x in app.cfg["models"] if enabled(app.cfg, x) and (allowed is None or x in allowed)]
                    return self.reply(200, {"object": "list", "data": [{"id": x, "object": "model", "owned_by": "sve"} for x in aliases]})
                if self.path.startswith('/v1/materials/'):
                    self.human()
                    if not app.materials: raise ConfigError('Materials disabled')
                    parts = self.path.strip('/').split('/')
                    if len(parts) == 3:
                        return self.reply(200, {'sha256': parts[2], **app.materials.get(parts[2])})
                    if len(parts) == 4 and parts[3] == 'blob':
                        return self.reply(200, {'sha256': parts[2], 'base64': base64.b64encode(app.materials.read(parts[2])).decode()})
                    raise ConfigError('Unknown materials route')
                if self.path.startswith('/v1/sle/'):
                    self.human()
                    if not app.cell: raise ConfigError('SLE disabled')
                    parts = self.path.strip('/').split('/')
                    if len(parts) == 3 and parts[2] == 'effects': return self.reply(200, {'effects': app.cell.effects()})
                    if len(parts) == 3 and parts[2] == 'audit': return self.reply(200, app.cell.audit())
                    if len(parts) == 4 and parts[2] == 'head': return self.reply(200, app.cell.head(parts[3]))
                    if len(parts) == 4 and parts[2] == 'candidate': return self.reply(200, app.cell.candidate(parts[3]))
                    if len(parts) == 4 and parts[2] == 'body': return self.reply(200, app.cell.body(parts[3]))
                    if len(parts) == 4 and parts[2] == 'certificate': return self.reply(200, app.cell.certificate(parts[3]))
                    raise ConfigError('Unknown SLE route')
                if self.path == "/v1/tfw" or self.path.startswith("/v1/tfw/"):
                    self.human()
                    if self.path == "/v1/tfw":
                        return self.reply(200, {"traces": app.traces.list()})
                    parts = self.path.strip("/").split("/")
                    if len(parts) == 4 and parts[2] == "by-task":
                        return self.reply(200, {"trace": app.traces.by_task(parts[3])})
                    if len(parts) == 3:
                        return self.reply(200, app.traces.get(parts[2]))
                    if len(parts) == 4 and parts[3] == "export":
                        return self.reply(200, app.cell.export(parts[2]) if app.cell else app.traces.export(parts[2]))
                    if len(parts) == 4 and parts[3] == "economics":
                        trace = app.traces.get(parts[2])
                        return self.reply(200, {"trace_id": trace["id"], "task_id": trace["task_id"], "approved_budget_usd": trace["packet"]["max_cost_usd"], "usage": app.ledger.task_costs(trace["task_id"]), "cost_basis": "operator coefficients; conservative uncertain usage; not provider invoice, subscription bill or ROI"})
                    return self.reply(404, {"error": "TFW route not found"})
                self.admin()
                if self.path == "/v1/operations":
                    return self.reply(200, app.ledger.summary())
                if self.path.startswith("/v1/jobs/"):
                    job = app.ledger.job(self.path.rsplit("/", 1)[-1])
                    if job:
                        # Registry credentials never occur in job payloads.
                        return self.reply(200, job)
                return self.reply(404, {"error": "Not found"})
            except RemoteError as e:
                self.reply(e.status, {"error": str(e)})
            except ConfigError as e:
                self.reply(409, {"error": str(e)})

        def sse(self, ans):
            # Complete buffered response. Tool calls and finish reasons are retained.
            events = []
            for choice in ans["choices"]:
                delta = dict(choice["message"])
                if isinstance(delta.get("tool_calls"), list):
                    delta["tool_calls"] = [{**call, "index": i} for i, call in enumerate(delta["tool_calls"])]
                events.append({"id": ans.get("id", "sve"), "object": "chat.completion.chunk", "created": ans.get("created", int(time.time())), "model": ans["model"], "choices": [{"index": choice.get("index", 0), "delta": delta, "finish_reason": None}]})
                events.append({"id": ans.get("id", "sve"), "object": "chat.completion.chunk", "model": ans["model"], "choices": [{"index": choice.get("index", 0), "delta": {}, "finish_reason": choice.get("finish_reason", "stop")}], "usage": ans.get("usage", {})})
            raw = ("".join("data: " + json.dumps(x, ensure_ascii=False) + "\n\n" for x in events) + "data: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            try:
                if self.path.startswith('/v1/materials/'):
                    self.human()
                    if not app.materials: raise ConfigError('Materials disabled')
                    body = self.body(app.cfg['materials']['max_upload_bytes'] * 4 // 3 + 65536)
                    if self.path == '/v1/materials/ingest':
                        if set(body) != {'name', 'kind', 'base64', 'data_class', 'source'}:
                            raise ConfigError('Invalid material ingestion fields')
                        raw = base64.b64decode(body['base64'], validate=True)
                        return self.reply(201, app.materials.ingest(body['name'], body['kind'], raw, body['data_class'], source=body['source']))
                    if self.path == '/v1/materials/hybrid':
                        if set(body) != {'name', 'refs'}: raise ConfigError('Hybrid requires name and refs')
                        return self.reply(201, app.materials.hybrid(body['name'], body['refs']))
                    raise ConfigError('Unknown materials action')
                if self.path.startswith('/v1/sle/'):
                    self.human()
                    if not app.cell: raise ConfigError('SLE disabled')
                    parts, body = self.path.strip('/').split('/'), self.body()
                    if len(parts) == 4 and parts[2] == 'replay': return self.reply(200, app.cell.replay(parts[3]))
                    actor = body.get('actor')
                    if len(parts) == 5 and parts[2] == 'effects':
                        if parts[4] == 'dispatch': return self.reply(200, app.cell.dispatch(parts[3], actor))
                        if parts[4] == 'reconcile': return self.reply(200, app.cell.reconcile(parts[3], actor, body.get('disposition'), body.get('rationale')))
                    raise ConfigError('Unknown SLE action')
                if self.path.startswith("/v1/tfw/"):
                    token = self.human()
                    body = self.body(app.cfg["gateway"]["max_request_bytes"] + app.cfg["wasm"]["max_input_bytes"])  # packets carry inline Wasm input
                    if self.path == "/v1/tfw/create":
                        if set(body) != {"plan", "packet"}:
                            raise ConfigError("TFW create requires exactly plan and packet")
                        return self.reply(201, app.traces.create(body["plan"], body["packet"]))
                    parts = self.path.strip("/").split("/")
                    if len(parts) != 4:
                        raise ConfigError("Invalid TFW action route")
                    return self.reply(200, app.trace_service.action(parts[2], parts[3], body, token))
                if self.path == "/v1/chat/completions":
                    # Authenticate before parsing an untrusted request body.
                    app.gateway.identity(self.token())
                    body = self.body()
                    ans = app.gateway.complete(self.token(), body, task_id=self.headers.get("X-SVE-Task-Id"))
                    return self.sse(ans) if body.get("stream") else self.reply(200, ans)
                if self.path == "/paperclip/heartbeat":
                    self.admin()
                    payload = self.body()
                    job = app.bridge.submit(payload)
                    deadline = time.monotonic() + app.cfg["paperclip"]["heartbeat_timeout_seconds"] - 15
                    while job["status"] in {"queued", "running"} and time.monotonic() < deadline:
                        if app.stop.wait(0.2):
                            break
                        job = app.ledger.job(job["id"])
                    if job["status"] == "finished":
                        return self.reply(200, job["result"])
                    return self.reply(503, {"error": "Heartbeat unfinished or interrupted; inspect /v1/jobs/<runId> before a new run", "status": job["status"]})
                return self.reply(404, {"error": "Not found"})
            except RemoteError as e:
                self.reply(e.status, {"error": str(e)})
            except BudgetError as e:
                self.reply(429, {"error": str(e), "type": "budget_limit"})
            except (ConfigError, ValueError) as e:
                self.reply(409 if "conflict" in str(e).lower() else 400, {"error": str(e)})
            except Exception as e:
                where = traceback.extract_tb(e.__traceback__)[-1]  # location only: messages may carry secrets
                print(json.dumps({"event": "http_failure", "error_type": type(e).__name__, "at": f"{Path(where.filename).name}:{where.lineno}"}), flush=True)
                self.reply(500, {"error": "Integration failure"})
    return Handler


def main():
    root = Path(__file__).resolve().parent.parent
    if not os.getenv("SVE_IN_CONTAINER"):
        load_env(root / ".env")
    cfg = load(os.getenv("SVE_CONFIG", str(root / "config/colony.yaml")))
    state = os.getenv("SVE_STATE_DIR", str(root / cfg["deployment"]["state_dir"]))
    # P0 fencing is an exclusive process lock on local disk. Do not use NFS or
    # run replicas against different copies of the same cell directory.
    Path(state).mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (Path(state) / 'cell.lock').open('a')
    import fcntl
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ConfigError('Another integration process owns this P0 cell') from None
    app = Application(cfg, root, state)
    if app.cell:
        app.cell.recover_claims()
    app.start_worker()
    host = "0.0.0.0" if os.getenv("SVE_IN_CONTAINER") else cfg["deployment"]["bind_host"]
    port = 8090 if os.getenv("SVE_IN_CONTAINER") else cfg["deployment"]["gateway_port"]
    server = ThreadingHTTPServer((host, port), handler(app))
    def shutdown(*_):
        app.stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    print(json.dumps({"event": "ready", "version": "1.2.0", "port": port}), flush=True)
    server.serve_forever(poll_interval=0.5)
    server.server_close()
    lock.close()


if __name__ == "__main__":
    main()
