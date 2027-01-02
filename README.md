# SVE × TFW Synergy v1.2.0

Self-hosted bounded human–AI work with immutable source snapshots, explicit verification and human canonical authority.

SVE author: **Dr. Artiom A. Kovnatsky**. TFW: **Sanzhar Aubakirov**, [trace-first-starter](https://github.com/saubakirov/trace-first-starter). This repository is an independent integration, not upstream endorsement or native TFW Full schema conformance.

Primary license: **SVE License v7.0** (LicenseRef-SVE-7.0), operative text in [LICENSE](LICENSE), [signed text](https://archive.org/details/sve-meta-license-v-7-0). Signed and published on 2 January 2027; in force for earlier works too, with Author adaptations possible until 22 March 2027, 22:22 CET. The supplied TFW starter retains its MIT license. Provenance and dependency notices: [PROVENANCE.json](PROVENANCE.json), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [RUNTIME_DEPENDENCIES.json](RUNTIME_DEPENDENCIES.json).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — implemented runtime, AntClass/AntRun/WorkGraph target and authority boundaries.
- [Operator guide](docs/OPERATOR_RU.md) — install, deploy, first calibration task and recovery.
- [Protocol](docs/PROTOCOL.md) — task/result contract, per-ant verification, common memory and Socratic two-pass.
- [Reference](docs/REFERENCE.md) — roles, config, commands, services and known limits.

Russian entry point: [START_HERE_RU.md](START_HERE_RU.md). Historical design, migration, licensing and validation documents are preserved in [docs/dao/v1_2](docs/dao/v1_2/INDEX.md). Earlier release snapshots remain in [docs/archive](docs/archive/).

## What v1.2 implements

- Local and S3-compatible food ingestion with immutable originals, cited chunks, exact snapshots and scoped MCP reads.
- Frozen TFW plans and hash-chained task journals; no model execution before owner approval.
- One active local P0 cell for candidate, evidence, separate review, Ed25519 certificate, body promotion and effect escrow.
- LLM, managed Hermes and bounded Core-Wasm execution behind explicit privacy and budget policies.
- PostgreSQL task leasing, content-addressed artifacts, Paperclip role adapters and human resolution.
- Bounded Hive missions with explicit AntClass selection, ordered stage fan-out, strict per-ant result protocol, append-only exact-key attempt claims, sealed Socratic tails and a separate final verifier.
- Verified backup/replica primitives and release artifacts; live infrastructure still requires environment-specific acceptance.

The current baseline does not prove a distributed ant fleet. Hive submits each stage before waiting, while the local integration process has one sequential worker. It supports ordered stages rather than a general DAG; memory lookup is exact `attempt_key` + `data_class`; scheduled feedback records `next_due` but has no daemon or automatic promotion. See [Architecture](docs/ARCHITECTURE.md).

## Local verification

Linux/WSL, Python 3.11+ and Docker Compose v2 are expected.

```bash
python3 scripts/check_release.py
./colony.sh runtime-install
./colony.sh test
.venv/bin/python -m pyflakes sve_runtime scripts tools tests
.venv/bin/python scripts/synergy_v12_demo.py --output demo-v12-output
./colony.sh init
./colony.sh validate
./colony.sh doctor
```

Choose and inspect a complete preset before `init`. Provider credentials remain separate; a ChatGPT or Claude subscription is not an API key. `doctor` without `--live` does not verify running containers, provider access, remote fleet, Paperclip, Hermes or object storage.

## Start services

```bash
./colony.sh up
./colony.sh doctor --live
./colony.sh paperclip-provision --dry-run
./colony.sh paperclip-provision
```

For configured local models, run `./colony.sh models-pull`. For remote deployment follow the [operator guide](docs/OPERATOR_RU.md) and record actual environment evidence before relying on the result.

## Materials and tasks

```bash
./colony.sh material add dialogue.txt --kind dialogue
./colony.sh material add paper.pdf --kind pdf
./colony.sh material add source.zip --kind software
./colony.sh food sync
./colony.sh food list
./colony.sh tfw create task.yaml
./colony.sh tfw approve-plan TRACE_ID
./colony.sh tfw status TRACE_ID
./colony.sh tfw evidence TRACE_ID evidence.yaml
./colony.sh tfw review TRACE_ID review.yaml
./colony.sh tfw accept TRACE_ID 'Accept this exact reviewed candidate'
./colony.sh tfw export TRACE_ID trace-export
```

Use material envelope hashes in `payload.food_refs`. A body task declares `payload.body: {project, expected_head}` and returns exactly `state`, `outputs`, `effects`. Effects default to an empty list and require a configured connector grant plus explicit dispatch.

## Bounded Hive calibration

```bash
./colony.sh hive create examples/hive/first_calibration.yaml
./colony.sh hive list
./colony.sh hive status MISSION_ID
./colony.sh hive step MISSION_ID
```

Repeat `status` and `step` after worker tasks finish until `candidate_ready` or `blocked`. `candidate_ready` still requires separate human review and acceptance. The exact result and tail schemas are in [Protocol](docs/PROTOCOL.md).

## Scope

This is bounded shadow work against accepted state. It does not claim active-active authority, automatic failover, fleet-wide scheduling, full SLE preprint conformance, P2P consensus or scientific truth from model agreement. SQLite/PostgreSQL are not a distributed transaction, receiver idempotency remains a receiver responsibility, and uncertain effects are never replayed automatically.
