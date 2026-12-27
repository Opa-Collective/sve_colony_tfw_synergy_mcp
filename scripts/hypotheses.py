"""Hypothesis-first cycle (antifragile ratchet) for the Phase Algebra kernel.
harvest  -> hive mission: readers find pearls in their own food piece as hypothesis cards, tails cross-read, architects
            formalize the ledger, a verifier checks anchors and falsifiability.
ledger   -> hypotheses YAML from a mission status: cards parsed, anchor quotes checked verbatim against the food, deduplicated.
dispatch -> isolated deterministic replicas per selected hypothesis and an optional deferred blind comparison.
score    -> verdict from compare tables against the baseline under metrics and thresholds declared before the run.
slice    -> big dialogues/notes into food pieces small enough to be read whole.
publish  -> results (lineage, ledgers, acceptance) to MEGA ant-food/SVE_results/, so they become food for the next round.
lineage  -> body iterations: init body 000 with its KPI table; accept moves HEAD to body i+1 only through the ratchet,
            and every verdict (also rejections) is a LINEAGE.md row, so each ant starts from the latest accepted body."""
import argparse
import json
import math
import re
import shlex
import shutil
from pathlib import Path

import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sve_runtime.hive import SOCRATES  # noqa: E402

CARD = ("H: <one falsifiable claim> || anchor: <piece>: \"<verbatim quote, 5-25 words>\" || predicts: <measurable effect on the baseline body> || "
        "metric: <passes|seconds|residual|orth|tail|converged|determinism|scaling|leakage|or a new KPI name> <lower|higher> <relative threshold, e.g. 20%> || "
        "guard: <metrics that must not regress> || test: <decisive A/B on the compare profiles> || context: <food pieces and code files the experiment needs> || cost: <S|M|L> || "
        "body: <yes|partial|no: already in body v1 (phase_algebra_kernel)?>")
LEVELS = {0: "Inventory: every idea in your piece that could matter for an SVD/eigen engine computed in Phase Algebra space (algebra, rotors, beats, schedules, "
             "shifts, separation, carry/ledger, invariants, diagnostics, precision, structure detection, streaming, verification, hardware export), implemented or not; "
             "one card per idea, a weak idea is still a card; mark in body whether body v1 already has it.",
          1: "Level 1 (warm-up): only cheap O(1)/O(n^2) instruments and switches on the EXISTING body (readings, skips, integrity checks, spectrum-only); no new solver.",
          2: "Level 2: beats of the four-beat pipeline on the existing body (polar first coming, separation by the largest gap, Wilkinson shift, layer as one matrix product, boost).",
          3: "Level 3: paradigm changes, starting from what exists (1+3+1 algebra, hyperbolic boost as a rotor, listening instead of descent, field-native bridge rotors of abc_phasealgebra)."}
FIELDS = ("H", "anchor", "predicts", "metric", "guard", "test", "context", "cost", "body")
ACCURACY_GUARDS = {
    "residual": "residual",
    "orth_u": "orth_u",
    "orth_v": "orth_v",
    "energy": "energy",
    "tail_max": "max_rel_vs_dgesdd",
    "tail_min": "min_rel_vs_dgesdd",
}
ACCURACY_EQUIVALENCE = 1.05
ACCURACY_FLOOR = 1e-12
SECONDS_EQUIVALENCE = 1.10
TAIL_TRUST_COLUMNS = {"tail_lower", "tail_upper", "tail_resolved"}


def harvest(a):
    food = json.loads(Path(a.food).read_text())
    pieces = a.pieces or list(food)
    focus = LEVELS[a.level]
    read = (f"{focus} Read your food piece completely; it may hide a pearl. Return in findings one hypothesis card per idea, exactly: {CARD}. "
            "Prefer ideas the current body (code_current_body) does not implement yet; declare metric and threshold BEFORE any result. "
            "If your piece lacks context a hypothesis needs, name it in blind_spots_request.")
    readers = [{"class": "screener" if a.screen else "digestor", "count": 1 if a.screen else a.readers, "food_refs": [food[p]] + [food[c] for c in a.context if c != p], "objective": f"[{p}] " + read, "attempt_key": f"pa-hyp:{a.round}:read:{p}"[:128]} for p in pieces]
    ledger = (f"{focus} Build the hypothesis ledger from all sealed readings and tails: merge duplicates, keep each verbatim anchor, sharpen the "
              f"prediction, metric, threshold and guard, list the context each experiment needs, and order by value per cost of the deciding test. "
              f"Return every surviving card in findings in the same format: {CARD}. Drop cards without an anchor or a falsifier.")
    spec = {"name": f"pa-hypotheses-{a.round}-L{a.level}", "owner": "human-operator", "data_class": "external", "complexity": "high", "risk": "low", "priority": 30,
            "max_cost_usd": a.budget, "objective": f"Harvest falsifiable hypotheses (level {a.level}) from the Phase Algebra food for the existing phase_algebra_kernel body.",
            "constraints": ["One food piece per reader; tails cross-read every reading.", "Inspiration is a source of hypotheses, never evidence.",
                            "Metrics and thresholds are declared before experiments; the Human selects which hypotheses get an ant."],
            "food_refs": sorted({food[p] for p in pieces + a.context}),
            "stages": [{"id": "read", "ants": readers, "quorum": max(1, -(-3 * sum(x["count"] for x in readers) // 4)), **({"tails": False} if a.screen or a.read_only else {})},
                       {"id": "ledger", "ants": [{"class": "architect", "count": 2, "objective": ledger, "attempt_key": f"pa-hyp:{a.round}:ledger"}]},
                       {"id": "verify", "ants": [{"class": "verifier", "objective": "Check every ledger card: anchor plausibly verbatim, claim falsifiable, metric and threshold declared, guard sensible, context sufficient. Name cards to drop.", "attempt_key": f"pa-hyp:{a.round}:verify"},
                                                     {"class": "socrates", "objective": SOCRATES, "attempt_key": f"pa-hyp:{a.round}:socrates"}]}]}
    if a.read_only:  # merging happens offline (ledger --stages read): merge prompts outgrow subscription relays and per-ant budgets
        spec["stages"] = spec["stages"][:1]
    Path(a.out).write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=200))
    print(json.dumps({"out": a.out, "readers": sum(x["count"] for x in readers)}))


def slice_(a):
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rx, seen = re.compile(a.grep, re.I) if a.grep else None, set()
    for path in map(Path, a.files):
        pieces, cur = [], ""
        paras = path.read_text(errors="replace").split("\n\n")
        if rx:  # relevance windows: keep a paragraph when it or a neighbour is dense in topic words, drop repeats across files
            dense = [len(rx.findall(x)) / max(1, len(x) / 1000) >= a.min_density for x in paras]
            keep = [any(dense[max(0, i - 1):i + 2]) and len(x) > 80 for i, x in enumerate(paras)]
            paras = [x for x, k in zip(paras, keep) if k and norm(x) not in seen and not seen.add(norm(x))]
        if not paras:
            continue
        for para in paras:
            if cur and len((cur + para).encode()) > a.max:
                pieces.append(cur); cur = ""
            cur += para[: a.max] + "\n\n"
        pieces.append(cur)
        for i, text in enumerate(pieces, 1):
            (out / f"{path.stem}_p{i:03d}.md").write_text(f"<!-- {path.name} piece {i}/{len(pieces)} -->\n" + text)
        print(path.name, len(pieces))


def publish(a):
    import os
    import boto3
    from botocore.config import Config
    s3 = boto3.client("s3", endpoint_url=a.endpoint, region_name="eu-central-1", aws_access_key_id=os.environ["MEGA_KEY"],
                      aws_secret_access_key=os.environ["MEGAKEY_SECRET"], config=Config(s3={"addressing_style": "path"}))
    files = [f for p in map(Path, a.paths) for f in ([p] if p.is_file() else sorted(p.rglob("*"))) if f.is_file() and "target" not in f.parts]
    for f in files:
        s3.upload_file(str(f), a.bucket, f"{a.prefix.rstrip('/')}/{f.as_posix()}")
    print(json.dumps({"bucket": a.bucket, "prefix": a.prefix, "files": len(files)}))


def parse(card):
    parts = {}
    for chunk in card.split("||"):
        key, _, value = chunk.strip().partition(":")
        if key.strip() in FIELDS:
            parts[key.strip()] = value.strip()
    return parts if parts.keys() >= {"H", "anchor", "metric"} else None


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def ledger(a):
    mission = json.loads(Path(a.status).read_text())
    food = {p.name.split(".")[0]: norm(p.read_text()) for d in a.food_dir for p in Path(d).iterdir() if p.is_file()}
    cards, seen = [], set()
    for member in (m for s in mission["stages"] if s["id"] in a.stages for m in s["members"] + s["tails"]):
        for item in ((member.get("result") or {}).get("protocol") or {}).get("findings", []):
            card = parse(item)
            if not card or norm(card["H"]) in seen:
                continue
            seen.add(norm(card["H"]))
            quoted = re.search(r"[\"'“](.+)[\"'”]", card["anchor"])
            quote = norm(quoted.group(1) if quoted else card["anchor"].partition(":")[2])
            card["anchor_piece"] = next((k for k, v in food.items() if quote and quote in v), None)
            card["anchor_verified"] = card["anchor_piece"] is not None
            card.update(id=f"H-{mission['name'].split('-')[2]}-{len(cards) + 1:02d}", source_ant=member["ant"], select=False)
            cards.append(card)
    Path(a.out).write_text(yaml.safe_dump(cards, sort_keys=False, allow_unicode=True, width=200))
    print(json.dumps({"out": a.out, "cards": len(cards), "anchors_verified": sum(c["anchor_verified"] for c in cards)}))


def issue_command(agent, title, pack, project=None):
    def remote(value):
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'

    return shlex.join(["./fleet", "cli", "issue", remote(agent), remote(title), remote(pack)] + ([remote(project)] if project else []))


def dispatch(a):
    if a.replicas < 1:
        raise ValueError("replicas must be positive")
    roles = a.replica_roles or ["independent implementation"] * a.replicas
    if len(roles) != a.replicas or any(not role.strip() for role in roles):
        raise ValueError("replica roles must contain one nonempty role per replica")
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    head = (Path(a.bodies) / "HEAD").read_text().strip()
    raw = yaml.safe_load(Path(a.hypotheses).read_text())
    if not isinstance(raw, list) or not raw:
        raise ValueError("hypotheses must be a nonempty YAML list")
    ids = [str(card.get("id", "")) for card in raw]
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", id_) for id_ in ids) or len(ids) != len(set(ids)):
        raise ValueError("hypothesis IDs must be unique safe names")
    cards = [card for card in raw if card.get("select") and (not a.ids or card["id"] in a.ids)]
    if not cards:
        raise ValueError("no selected hypotheses")
    counters = {"large": 0, "small": 0}
    for card in cards:
        pool_name = "large" if card.get("cost", "M").strip()[:1] in {"M", "L"} else "small"
        pool = getattr(a, pool_name + "_agents")
        if not pool:
            raise ValueError(pool_name + " agent pool must not be empty")
        runs = []
        for replica in range(1, a.replicas + 1):
            run = card["id"] if a.replicas == 1 else f"{card['id']}-r{replica:02d}-of-{a.replicas:02d}"
            runs.append(run)
            pack = out / f"{run}.md"
            independence = ("" if a.replicas == 1 else
                            f"Replica {replica}/{a.replicas}. Work independently: do not inspect sibling replicas before REPORT.md is complete. "
                            "Use the identical declared profiles and input seeds; implementation randomness, if any, must be recorded.\n\n")
            pack.write_text(f"""# {run}: one ant, one hypothesis

{yaml.safe_dump({k: card[k] for k in FIELDS if k in card}, sort_keys=False, allow_unicode=True, width=200)}
{independence}Independent role: {roles[replica - 1]}. Run identity: `{run}`. Baseline body: `{head}`. Write only to `./{run}/` and never edit body HEAD.

Context (read-only): /projects/phase_algebra/food/ (pieces named above), /{a.bodies}/{head}/body (current HEAD body, your
baseline; its KPI table is /{a.bodies}/{head}/table.txt and the history is /{a.bodies}/LINEAGE.md), project charter /{Path(a.bodies).parent}/BRIEF.md,
/projects/phase_algebra/archive (earlier work: abc_phasealgebra, dao), /projects/phase_algebra/acceptance (baseline tables).

Do:
1. Copy the HEAD body (iteration {head}) to ./{run}/ and implement the hypothesis as a switchable route; keep the baseline route unchanged.
2. Run `cargo test --release` and the compare harness for BOTH routes on all profiles (Docker or native with OpenBLAS); save the two tables
   as ./{run}/baseline_table.txt and ./{run}/candidate_table.txt (exact program output).
3. REPORT.md: what was built, the declared metric and threshold (unchanged from this card), measured deltas, negative results, and
   any new failing input as a stress profile proposal. Preserve every reproducible useful mechanism as a named tool with its domain and cost.
   Add child hypotheses for new evidence/synergies with fresh pre-registered metrics; never change this card's threshold after seeing results.
""")
            agent = pool[counters[pool_name] % len(pool)]
            counters[pool_name] += 1
            print(issue_command(agent, f"{run}: {card['H'][:90]}", pack.as_posix(), a.paperclip_project))
        if a.replicas > 1 and a.verifier_agent:
            compare = out / f"{card['id']}-compare.md"
            labels = [f"R{i:02d}: ./{run}/baseline_table.txt + candidate_table.txt" for i, run in enumerate(runs, 1)]
            compare.write_text(f"""# {card['id']}: blind replica comparison

Start only after all {a.replicas} replicas have complete raw tables and REPORT.md files. Before review, copy each result under its anonymous label and hide agent/model identity.

{chr(10).join(labels)}

Require the same body `{head}`, profiles, inputs and seeds. Run `scripts/hypotheses.py score` for every candidate with the pre-registered metric `{card['metric']}`. Reject missing or mismatched evidence. Rank only ratchet-accepted candidates by declared gain; use guards and repeated warmed timing only as tie-breakers. Preserve disagreements and select one implementation unchanged—do not merge candidates. If none passes, body HEAD stays unchanged.
""")
            print("# DEFER until every replica artifact is collected:")
            print(issue_command(a.verifier_agent, f"{card['id']}: blind comparison of {a.replicas} replicas", compare.as_posix(), a.paperclip_project))


def table(path):
    lines = [x.split() for x in Path(path).read_text().splitlines() if x.strip()]
    if not lines:
        raise ValueError(f"empty table: {path}")
    head = lines[0]
    malformed = [
        i
        for i, row in enumerate(lines[1:], 2)
        if len(row) != len(head) and row[0] not in {"Archive", "exit", "#"}
    ]
    if malformed:
        raise ValueError(f"malformed table rows in {path}: {malformed}")
    rows = [dict(zip(head, row)) for row in lines[1:] if len(row) == len(head)]
    selected = [r for r in rows if r.get("method", "four_beat").startswith("four_beat")]
    result = {r["profile"]: r for r in selected}
    if len(result) != len(selected):
        raise ValueError(f"duplicate kernel profile in {path}")
    return result


def score(a):
    print(json.dumps(verdict(a.baseline, a.candidate, a.metric), indent=1))


def kpi(path):
    rows = table(path).values()
    return {"profiles": len(rows), "converged": sum(r["converged"] == "true" for r in rows), "passes": sum(float(r["passes"]) for r in rows),
            "seconds": sum(float(r.get("seconds", 0)) for r in rows), "worst_residual": max(float(r["residual"]) for r in rows),
            "worst_orth": max(float(r["orth_u"]) for r in rows), "tail": sum(float(r.get("min_rel_vs_dgesdd", 0)) for r in rows)}


def lineage(a):
    root = Path(a.root)
    if a.action == "init":
        shutil.copytree(a.body, root / "000" / "body", ignore=shutil.ignore_patterns("target"))
        shutil.copy(a.table, root / "000" / "table.txt")
        (root / "HEAD").write_text("000\n")
        (root / "LINEAGE.md").write_text("| body | parent | hypothesis | metric | gain | verdict | KPI |\n|---|---|---|---|---|---|---|\n"
                                         f"| 000 | - | baseline | - | - | head | `{json.dumps(kpi(a.table))}` |\n")
        return print("body 000 is HEAD")
    head = (root / "HEAD").read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", str(a.id)):
        raise ValueError("hypothesis ID must be a safe name")
    card = next(c for c in yaml.safe_load(Path(a.hypotheses).read_text()) if c["id"] == a.id)
    result = verdict(root / head / "table.txt", a.table, card["metric"])
    if a.action == "retain":
        if not a.use_when or not a.limitations:
            raise ValueError("retain requires --use-when and --limitations")
        target = root / "tools" / a.id
        if target.exists():
            raise FileExistsError("retained tool already exists: " + a.id)
        shutil.copytree(a.body, target / "body", ignore=shutil.ignore_patterns("target"))
        shutil.copy(a.table, target / "table.txt")
        if a.report:
            shutil.copy(a.report, target / "REPORT.md")
        record = {"id": a.id, "parent": head, "metric": card["metric"], "result": result,
                  "use_when": a.use_when, "limitations": a.limitations, "kpi": kpi(a.table)}
        (target / "TOOL.yaml").write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True))
        with open(root / "LINEAGE.md", "a") as f:
            f.write(f"| tool:{a.id} | {head} | {a.id} | {card['metric']} | {result['gain']} | retain-tool | `{json.dumps(kpi(a.table))}` |\n")
        return print(json.dumps(record, indent=1))
    label = f"{int(head) + 1:03d}" if result["verdict"] == "accept" else "rejected"
    if label != "rejected":
        shutil.copytree(a.body, root / label / "body", ignore=shutil.ignore_patterns("target"))
        shutil.copy(a.table, root / label / "table.txt")
        (root / "HEAD").write_text(label + "\n")
    with open(root / "LINEAGE.md", "a") as f:
        f.write(f"| {label} | {head} | {a.id} | {card['metric']} | {result['gain']} | {result['verdict']} | `{json.dumps(kpi(a.table))}` |\n")
    print(json.dumps(result, indent=1))


def verdict(baseline, candidate, declared):
    base, cand = table(baseline), table(candidate)
    if base.keys() != cand.keys():
        raise ValueError(f"profile mismatch: baseline={sorted(base)} candidate={sorted(cand)}")
    metric, direction, threshold = declared.split()[:3]
    if direction not in {"lower", "higher"}:
        raise ValueError(f"metric direction must be lower or higher: {declared}")
    column = {"orth": "orth_u", "tail": "min_rel_vs_dgesdd"}.get(metric, metric)
    value = lambda t, p, column: float(t[p][column])
    trust_schema = [TAIL_TRUST_COLUMNS <= set(t[p]) for t in (base, cand) for p in base]
    if any(trust_schema) and not all(trust_schema):
        raise ValueError("tail trust columns must be present in every baseline and candidate row")
    trusted_tail = all(trust_schema)
    if trusted_tail:
        for t in (base, cand):
            for p in base:
                lower, upper = value(t, p, "tail_lower"), value(t, p, "tail_upper")
                resolved = t[p]["tail_resolved"]
                if not (math.isfinite(lower) and math.isfinite(upper) and 0 <= lower <= upper):
                    raise ValueError(f"invalid tail trust interval: {p}")
                if resolved not in {"true", "false"} or (resolved == "true") != (lower > 0):
                    raise ValueError(f"inconsistent tail resolution: {p}")
    profiles = list(base)
    if trusted_tail and column in {"max_rel_vs_dgesdd", "min_rel_vs_dgesdd"}:
        profiles = [p for p in profiles if base[p]["tail_resolved"] == cand[p]["tail_resolved"] == "true"]
    total = lambda t: sum(float(t[p][column]) if column != "converged" else t[p][column] == "true" for p in profiles)
    b, c = total(base), total(cand)
    if not math.isfinite(b) or not math.isfinite(c):
        raise ValueError(f"non-finite primary metric: baseline={b} candidate={c}")
    if not profiles:
        gain = -math.inf
    elif direction == "lower":
        gain = (b - c) / b if b else (0.0 if c == 0 else -math.inf)
    else:
        gain = (c - b) / max(b, 1e-300)
    guarded = set(ACCURACY_GUARDS.values()) | {"passes", "seconds"}
    if any(not math.isfinite(value(t, p, field)) for t in (base, cand) for p in base for field in guarded):
        raise ValueError("non-finite guard metric")
    regressions = [
        f"{p}:{name}"
        for p in base
        for name, guard_column in ACCURACY_GUARDS.items()
        if not name.startswith("tail_")
        if value(cand, p, guard_column) > max(ACCURACY_FLOOR, ACCURACY_EQUIVALENCE * value(base, p, guard_column))
    ]
    regressions += [
        f"{p}:tail_resolution"
        for p in base
        if trusted_tail and base[p]["tail_resolved"] == "true" and cand[p]["tail_resolved"] != "true"
    ]
    regressions += [
        f"{p}:{name}"
        for p in base
        for name in ("tail_max", "tail_min")
        if not trusted_tail or base[p]["tail_resolved"] == cand[p]["tail_resolved"] == "true"
        if value(cand, p, ACCURACY_GUARDS[name])
        > max(ACCURACY_FLOOR, ACCURACY_EQUIVALENCE * value(base, p, ACCURACY_GUARDS[name]))
    ]
    regressions += [
        f"{p}:passes"
        for p in base
        if value(cand, p, "passes") > value(base, p, "passes")
    ]
    regressions += [
        f"{p}:seconds"
        for p in base
        if value(cand, p, "seconds") > SECONDS_EQUIVALENCE * value(base, p, "seconds")
    ]
    lost = [p for p in base if base[p].get("converged") == "true" and cand.get(p, {}).get("converged") != "true"]
    accept = gain >= float(threshold.rstrip("%")) / 100 and not regressions and not lost
    disposition = "promote" if accept else "retain-tool" if any(r.get("converged") == "true" for r in cand.values()) else "reject-claim"
    return {"metric": declared, "baseline": b, "candidate": c, "gain": round(gain, 4), "guard_regressions": regressions,
            "lost_convergence": lost, "verdict": "accept" if accept else "reject", "disposition": disposition}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("harvest"); h.add_argument("--round", required=True); h.add_argument("--level", type=int, choices=LEVELS, required=True)
    h.add_argument("--food", required=True); h.add_argument("--pieces", nargs="*"); h.add_argument("--context", nargs="*", default=[], help="pieces every reader also gets"); h.add_argument("--readers", type=int, default=2)
    h.add_argument("--budget", type=float, default=6); h.add_argument("--screen", action="store_true", help="cheap screeners, one per piece, no tails");
    h.add_argument("--read-only", action="store_true", help="only the read stage, no tails; merge offline with ledger --stages read"); h.add_argument("--out", required=True)
    l = sub.add_parser("ledger"); l.add_argument("--status", required=True); l.add_argument("--food-dir", nargs="+", required=True); l.add_argument("--out", required=True); l.add_argument("--stages", nargs="+", default=["ledger"])
    d = sub.add_parser("dispatch"); d.add_argument("--hypotheses", required=True); d.add_argument("--out-dir", required=True)
    d.add_argument("--replicas", type=int, default=1); d.add_argument("--ids", nargs="*")
    d.add_argument("--replica-roles", nargs="+", help="one independent role prompt per replica")
    d.add_argument("--large-agents", nargs="+", default=["SVE-builder-codex-user", "SVE-architect-claude-user"])
    d.add_argument("--small-agents", nargs="+", default=["SVE-warden-copilot-user", "SVE-janitor-copilot-user"]); d.add_argument("--bodies", default="projects/phase_algebra/bodies")
    d.add_argument("--verifier-agent", help="emit a deferred blind-comparison issue after replicated runs")
    d.add_argument("--paperclip-project", help="Paperclip project for the dashboard, e.g. 'Phase Algebra Engine'")
    c = sub.add_parser("slice"); c.add_argument("files", nargs="+"); c.add_argument("--max", type=int, default=30000); c.add_argument("--out-dir", required=True)
    c.add_argument("--grep", help="topic regex: keep only dense windows (dialogues, notes)"); c.add_argument("--min-density", type=float, default=4.0, help="matches per KB")
    u = sub.add_parser("publish"); u.add_argument("paths", nargs="+"); u.add_argument("--bucket", default="ant-food"); u.add_argument("--prefix", default="SVE_results/phase_algebra")
    u.add_argument("--endpoint", default="https://s3.eu-central-1.s4.mega.io")
    g = sub.add_parser("lineage"); g.add_argument("action", choices=["init", "accept", "retain"]); g.add_argument("--root", default="projects/phase_algebra/bodies")
    g.add_argument("--body"); g.add_argument("--table"); g.add_argument("--hypotheses"); g.add_argument("--id")
    g.add_argument("--report"); g.add_argument("--use-when"); g.add_argument("--limitations")
    s = sub.add_parser("score"); s.add_argument("--baseline", required=True); s.add_argument("--candidate", required=True)
    s.add_argument("--metric", required=True, help="e.g. 'passes lower 20%%'")
    a = ap.parse_args()
    {"harvest": harvest, "ledger": ledger, "dispatch": dispatch, "score": score, "lineage": lineage, "slice": slice_, "publish": publish}[a.cmd](a)


if __name__ == "__main__":
    main()
