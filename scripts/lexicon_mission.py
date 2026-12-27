"""Build a 3+1 cross-fitting anthill mission (two sons split the reality, a pinned replica pair on one house,
a mother witness on the whole, a gathering merge ant, a verifier) for the sve-lexicon Wasm module."""
import argparse
import hashlib
import html
import json
import re
import struct
from pathlib import Path

import yaml


def text_items(path):
    if path.name == "metadata.json":
        meta = json.loads(path.read_text())
        meta = meta.get("metadata", meta)
        return [meta["title"] + ". " + re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", meta.get("description", "")))).strip()]
    return [x.strip() for x in path.read_text().split("\n\n") if x.strip()]


def audio_items(path, window=500, step=4):
    raw = path.read_bytes()
    channels, bits = struct.unpack_from("<H", raw, 22)[0], struct.unpack_from("<H", raw, 34)[0]
    if raw[:4] != b"RIFF" or channels != 1 or bits != 16:
        raise SystemExit(f"{path}: need mono 16-bit PCM WAV")
    data = raw[raw.index(b"data") + 8:]
    samples = [x >> 8 for x in struct.unpack(f"<{len(data) // 2}h", data[:len(data) // 2 * 2])][::step]
    return [samples[i:i + window] for i in range(0, len(samples), window)]


def image_items(path):
    raw = path.read_bytes()
    _, width, height, _, pixels = re.match(rb"(P6)\s+(\d+)\s+(\d+)\s+(\d+)\s(.*)", raw, re.S).groups()
    width, height = int(width), int(height)
    gray = [sum(pixels[i:i + 3]) // 3 for i in range(0, width * height * 3, 3)]
    return [gray[r * width:(r + 1) * width] for r in range(height)]


def video_items(path):
    header, *frames = path.read_bytes().split(b"FRAME\n")
    width, height = (int(re.search(rb"%s(\d+)" % k, header).group(1)) for k in (b"W", b"H"))
    return [list(f[:width * height]) for f in frames]


READERS = {"text": text_items, "audio": audio_items, "image": image_items, "video": video_items}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--set", required=True, help="shard set id, unique per learned data chunk")
    ap.add_argument("--module", required=True, help="sve-lexicon .wasm")
    ap.add_argument("--houses", required=True, help="son1,son2,pair,mother fleet houses (inventory names)")
    ap.add_argument("--quantum", type=int, default=8)
    ap.add_argument("--dim", type=int, default=16)
    ap.add_argument("--out", required=True)
    for modality in READERS:
        ap.add_argument("--" + modality, nargs="*", default=[], type=Path)
    a = ap.parse_args()
    son1, son2, pair, mother = a.houses.split(",")
    data = {m: [x for p in getattr(a, m) for x in READERS[m](p)] for m in READERS if getattr(a, m)}
    module = hashlib.sha256(Path(a.module).read_bytes()).hexdigest()

    def learn(key, part, of, house, objective):
        return {"class": "ant", "objective": objective, "attempt_key": f"lexicon:{a.set}:{key}",
                "wasm": {"module_sha256": module, "house": house,
                         "input": {"op": "learn", "shard": {"set": a.set, "part": part, "of": of}, "dim": a.dim, "quantum": a.quantum, "data": data}}}
    spec = {"name": a.name, "objective": f"Learn the shared lexicon of '{a.set}' ({', '.join(f'{m}:{len(v)}' for m, v in data.items())} items) split across houses; "
                                         "every son learns only its part, the mother witness learns the whole, and the merge must agree exactly.",
            "data_class": "external", "complexity": "low", "risk": "low", "max_cost_usd": 0.5,
            "constraints": ["Ants only execute the approved module in the bounded sandbox; no network, files or deployment.",
                            "Exact integer statistics: any disagreement between partitions or replicas is a negative result."],
            "stages": [
                {"id": "sons", "ants": [
                    learn("son-0", 0, 2, son1, f"Son 1: learn part 0/2 on {son1}."),
                    learn("son-1", 1, 2, son2, f"Son 2: learn part 1/2 on {son2} (a different house)."),
                    learn("pair-0", 0, 2, pair, f"Replica: learn part 0/2 on {pair} (same-house pair)."),
                    learn("pair-1", 1, 2, pair, f"Replica: learn part 1/2 on {pair} (same-house pair)."),
                    learn("mother", 0, 1, mother, f"Mother witness: learn the whole set on {mother}.")]},
                {"id": "merge", "ants": [{"class": "ant", "objective": "Merge the sons, check replicas and the mother witness; output the shared dictionary.",
                                          "attempt_key": f"lexicon:{a.set}:merge", "wasm": {"module_sha256": module, "input": {"op": "merge"}, "gather": "sons"}}]},
                {"id": "verify", "ants": [{"class": "verifier", "attempt_key": f"lexicon:{a.set}:verify",
                                           "objective": "From the sealed ant conclusions check: each son ran on its declared house, the merge reports agree=true with "
                                                        "replicas_identical=2 and partitions /1 and /2 complete; any other outcome is a negative result naming the ant."}]}]}
    Path(a.out).write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=200))
    print(json.dumps({"out": a.out, "module_sha256": module, "items": {m: len(v) for m, v in data.items()}, "input_bytes": len(json.dumps(data))}))


if __name__ == "__main__":
    main()
