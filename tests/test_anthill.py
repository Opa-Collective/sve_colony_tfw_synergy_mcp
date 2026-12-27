import hashlib
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scripts.build_wasm_demo import build
from sve_runtime.anthill import run_once
from sve_runtime.config import load
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class FakeColony:
    """Minimal colony-api: one anthill task, artifact CAS, completion record."""
    def __init__(self, task):
        self.task, self.artifacts, self.completed = task, {}, None
        colony = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, code, body, kind="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code); self.send_header("content-type", kind); self.send_header("content-length", str(len(data))); self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                sha = self.path.rsplit("/", 1)[-1]
                self.send(200, colony.artifacts[sha], "application/octet-stream") if sha in colony.artifacts else self.send(404, {"error": "missing"})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                if self.path == "/v1/tasks/lease":
                    assert json.loads(body)["roles"] == ["anthill", "anthill@" + json.loads(body)["worker_id"].split("/")[0]]
                    task, colony.task = colony.task, None
                    return self.send(200, task)
                if self.path == "/v1/artifacts":
                    sha = hashlib.sha256(body).hexdigest(); colony.artifacts[sha] = body
                    return self.send(200, {"sha256": sha})
                colony.completed = json.loads(body)
                self.send(200, {"ok": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class AnthillTests(unittest.TestCase):
    def test_lane_runs_real_wasm_and_reports_replayable_protocol(self):
        _, module = build()
        sha = hashlib.sha256(module).hexdigest()
        policy = load(ROOT / "config/colony.example.yaml")["wasm"]
        colony = FakeColony({"id": "t1", "payload": {"wasm": {"module_sha256": sha, "input": {"n": 3}}, "wasm_policy": policy}})
        colony.artifacts[sha] = module
        try:
            self.assertEqual(run_once(colony.url, "token", "contabo-1/0"), "needs_human")
            self.assertIsNone(run_once(colony.url, "token", "contabo-1/0"))
            result = colony.completed["result"]
            self.assertEqual((colony.completed["worker_id"], result["house"], result["provider_family"]), ("contabo-1/0", "contabo-1", "wasm"))
            self.assertIn(result["execution"]["output_sha256"], colony.artifacts)
            self.assertIn(result["execution"]["output_sha256"], result["ant_protocol"]["verification_steps"][0])
            self.assertEqual(json.loads(colony.artifacts[result["result_artifact_sha256"]]), {k: v for k, v in result.items() if k != "result_artifact_sha256"})
        finally:
            colony.close()

    def test_tampered_module_is_reported_not_executed(self):
        _, module = build()
        colony = FakeColony({"id": "t2", "payload": {"wasm": {"module_sha256": "b" * 64, "input": {}}, "wasm_policy": load(ROOT / "config/colony.example.yaml")["wasm"]}})
        colony.artifacts["b" * 64] = module
        try:
            self.assertEqual(run_once(colony.url, "token", "contabo-2/1"), "quarantine")
            self.assertIn("differ", colony.completed["result"]["message"])
        finally:
            colony.close()
