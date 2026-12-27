# SVE × TFW Synergy v1.2.0 — validation, 10.10.2026

Environment: Linux x86_64, Python 3.12.14. All 38 installed runtime dependencies are exactly pinned in requirements-runtime.txt; pip check passes. Current evidence uses the `-v12` filenames in docs/validation/. Unsuffixed files there and TEST_REPORT_v1_1.md are historical v1.1 evidence.

| Check | Observed scope |
|---|---|
| Python | 131 tests pass after clean archive extraction (42.871 s): 90 retained tests + 41 food/integration tests. The final executable/config/deployment source is byte-identical to that tested archive; only evidence documents/logs and captured synthetic examples were finalized afterward. |
| Formats / originals | Real pypdf two-page text extraction, ZIP member inspection, Unicode chunks, original SHA-256/CAS, page/path/line/character locators, opaque and quarantined materials, hybrid private/external rules. No package execution on ingestion. |
| Continuity | Immutable digestions/snapshots, packet and approved-plan binding, retained source versions, source changes do not alter frozen tasks, tampered CAS/index references rejected. |
| Sources | Real local directory and file-descriptor operations, symlink/FIFO rejection, exclusions, bounded resumable batches, fairness, complete-scan tombstones, process writer locks. |
| S3 | Real boto3/botocore client with explicit Stubber responses: ListObjectsV2 pagination, prefix/size limits, IfMatch, complete streaming GetObject, actual SHA-256 rather than ETag. No live MEGA/S3 account was contacted. |
| MCP | Official mcp 2.3.0 client/server; actual HTTP and stdio subprocess handshakes, four tools, two resource templates, scoped reads/search, private/external keys, Host/Origin/request bounds and persistent trace quotas. |
| Human | Actual HTTP access and original-byte/hash checks, private key rejected on human-only routes, human draft inspection permitted before agent approval, safe text presentation and original download. Browser visual rendering is not claimed. |
| SQLite / volumes | Trace/food DELETE journal and writer synchronous=EXTRA; cold MCP reads create no WAL/SHM. Generated primary/replica state mounts are read-only. Actual Docker mount/container execution is not claimed. |
| LLM / Hermes | Explicit model-response fixtures exercise bounded on-demand bites and read receipts. Managed Hermes retains native tool calls and gets food through its task-scoped inference gateway. Paid/native model execution was not performed. |
| Food backup | Actual SQLite backup API, independent CAS copies, hash/reference/database validation, restore, read-only replica grants, corrupt/extra/symlink rejection, age/disk bounds, same-second retention. |
| Replica refresh | Real filesystem staging/swap/restore with explicit SSH/rsync/Docker/health fixtures. Pinned-host command contract, primary fence, process lock, failed boot rollback and failed rename restart are exercised. Read-only ACL service/timer templates are included for newly created snapshots; no live SSH transfer, ACL activation or systemd installation. |
| Existing authority | Existing Wasmtime bounds/replay, Ed25519 body promotion, trace/evidence/review integrity and held/claimed/uncertain external-effect cases remain in the suite. |
| Full example | PDF + Markdown + ZIP source sync → frozen hybrid food → actual HTTP MCP reads → Wasm/body → human fixture acceptance → Ed25519 certificate → one loopback escrow delivery → exported offline replay → verified food replica. Three originals and three MCP bites; lifecycle DONE. |
| YAML | All six complete presets: strict validation, disposable clean init/render, selected-service dependencies, read-only mounts and credential-domain checks. Public Compose templates regenerated; integration/food container UID:GID follows the init/render operator and private usage/backup mounts are precreated. The nonroot identity contract is tested with explicit UID/GID fixtures; no unprivileged Docker boot is claimed. Docker Compose CLI was unavailable. |
| Migration | Actual recovered v1.1 Contabo YAML migrated without changing its input or overwriting an existing output. Actual v1.1 code created a material that v1.2 digested without changing its old envelope/original. |
| Licenses/source | Exact SVE v5.5 SHA-256 and Git blob preserved; all 139 original TFW files and four SQL files byte-identical to v1.1. Third-party copyright/permissions retained. Rust external dependency lock unchanged; only first-party versions/health string changed. |
| Syntax / dependencies | Python compileall, five bash scripts, both HTML inline scripts and ui/app.js syntax pass; pip check passes. |
| Archive | Complete SHA256SUMS, ZIP CRC, secret/state/cache exclusions and executable shell entrypoint metadata checked by build_release_v12.py; final clean-extraction details in the accompanying validation JSON. |

The task/PostgreSQL/Paperclip/model APIs in the integration tests are explicit loopback fixtures. Human/reviewer names use the existing shared human credential model; they are attribution, not independently authenticated named identities. One expected redacted RuntimeError event is fault injection, not a suite failure. Archived controlled-v12 data is synthetic historical proof; run synergy_v12_demo.py to generate a fresh demonstration and replica age.

Not performed: Contabo installation/boot, live MEGA credentials/storage, Docker daemon/native PostgreSQL/Paperclip/Hermes boot, real offsite SSH/rsync or systemd timer activation, paid APIs, current Rust compilation/tests (Cargo unavailable), independent security audit, domain/scientific or load benchmarks. The four Rust tests recorded for v1.1 were not rerun for v1.2.

This is a source release for one active local integration cell with a verified read-only food mirror. Food backup is not an application HA/automatic writer failover or a replacement for full operational database/signing-key/outbox recovery. Static bearer keys are for trusted private hosts; individual tenants require their own identity/ACL boundary. Source documents and their backups keep their own privacy and copyright obligations.

Reproduce locally:

```bash
python3 scripts/check_release.py
./colony.sh runtime-install
./colony.sh test
.venv/bin/python scripts/validate_v12_presets.py
.venv/bin/python scripts/synergy_v12_demo.py --output NEW_DEMO_DIRECTORY
.venv/bin/python -m pip check
```

Deployment instructions and an actual-environment probe are in FOOD_DEPLOYMENT_v1_2_RU.md and scripts/live_acceptance_v12.py. That probe does not automatically accept a result or dispatch an external effect.

SQLite storage background: https://www.sqlite.org/wal.html#read_only_databases. MCP SDK/MEGA S4 source references are also recorded in the digestion documentation and third-party notices.
