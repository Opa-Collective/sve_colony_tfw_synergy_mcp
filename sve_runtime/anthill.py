"""Anthill (Муравейник) on a fleet house: every lane is an ant, a mini-CPU that leases approved
anthill tasks over the tailnet and runs Core-Wasm in the bounded sandbox. Houses hold only the lease token."""
import base64
import hashlib
import json
import os
import socket
import threading

from .config import ConfigError
from .hive import encoded
from .http import RemoteError, request
from .sandbox import isolated

ROLE = "anthill"


def run_once(api, token, worker_id):
    house = worker_id.rsplit("/", 1)[0]
    task = request(api + "/v1/tasks/lease", token, {"worker_id": worker_id, "lease_seconds": 900, "roles": [ROLE, ROLE + "@" + house]}, method="POST")
    if not task:
        return None
    payload = task["payload"]
    module_sha = payload["wasm"]["module_sha256"]
    raw_input = encoded(payload["wasm"]["input"]).encode()
    input_sha = hashlib.sha256(raw_input).hexdigest()
    base = {"role": ROLE, "runtime": "wasm", "house": house, "provider_family": "wasm", "human_required": True, "hard_gates": {}}
    try:
        module = request(api + "/v1/artifacts/" + module_sha, token, raw_response=True)
        if hashlib.sha256(module).hexdigest() != module_sha:
            raise ConfigError("Wasm module bytes differ from module_sha256")
        run = isolated("wasm", {"module": base64.b64encode(module).decode(), "input": base64.b64encode(raw_input).decode()}, payload["wasm_policy"])
        output_sha = request(api + "/v1/artifacts", token, encoded(run["output"]).encode(), method="POST")["sha256"]
        outcome, summary = "needs_human", run["output"].get("summary")
        result = {**base, "execution": {"module_sha256": module_sha, "input_sha256": input_sha, "output_sha256": output_sha,
                                        "fuel_used": run["fuel_used"], "runtime": run["runtime"]},
                  "ant_protocol": {
                      "conclusion": f"Module {module_sha[:12]} on input {input_sha[:12]} produced output {output_sha} on {house}."
                                    + (f" Guest summary: {summary[:2000]}" if isinstance(summary, str) else ""),
                      "verification_steps": [f"Replay module {module_sha} on input {input_sha} with the same wasm_policy on another house; expect output {output_sha}."],
                      "checks_run": [f"Core-Wasm executed in the bounded sandbox on {house} ({run['runtime']}, fuel {run['fuel_used']})."],
                      "unchecked": ["Independent replay on a different house"], "uncertainty": [], "counterexamples": [],
                      "blind_spots_request": "Is this computation the right decomposition of the mission?", "task_reframe": []}}
    except (ConfigError, RemoteError) as error:  # the failure itself is the ant's reported result
        outcome, result = "quarantine", {**base, "error_type": type(error).__name__, "message": str(error)}
    result["result_artifact_sha256"] = request(api + "/v1/artifacts", token, json.dumps(result, ensure_ascii=False).encode(), method="POST")["sha256"]
    request(f"{api}/v1/tasks/{task['id']}/complete", token, {"worker_id": worker_id, "outcome": outcome, "result": result}, method="POST")
    return outcome


def main():
    api, token = os.environ["SVE_COLONY_URL"].rstrip("/"), os.environ["COLONY_API_TOKEN"]
    house, lanes = os.environ.get("SVE_HOUSE") or socket.gethostname(), int(os.environ.get("SVE_ANT_LANES") or os.cpu_count())
    stop = threading.Event()

    def lane(index):
        worker_id = f"{house}/{index}"
        while not stop.is_set():
            try:
                if run_once(api, token, worker_id) is None:
                    stop.wait(5)
            except Exception as error:  # keep the lane alive across network/service restarts
                print(json.dumps({"event": "ant_lane_retry", "worker": worker_id, "error_type": type(error).__name__}), flush=True)
                stop.wait(15)

    threads = [threading.Thread(target=lane, args=(i,), name=f"ant-{i}") for i in range(lanes)]
    for thread in threads:
        thread.start()
    print(json.dumps({"event": "anthill_started", "house": house, "lanes": lanes}), flush=True)
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
