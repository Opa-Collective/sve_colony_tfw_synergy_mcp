# v0.9.0 verification — 2026-10-04

| Check | Result / scope |
|---|---|
| Python unittest | 32 passed; local HTTP fixtures and temporary SQLite |
| Rust workspace | 3 unit tests passed; all workspace crates compiled with locked dependencies |
| Rust formatting | cargo fmt --all --check |
| Compose | All generated profiles validated using Compose v2.39.3 config --quiet |
| Python/shell/UI syntax | compileall, bash -n, node --check |
| Clean archive | Fresh extraction, init, validate, provisioning dry-run, secret/hash checks |
| Original migrations | 0001–0003 SHA-256 identical to the uploaded v0.5 seed |
| Upstream checks | Explicit source commits and container tag existence checked |

Fixtures exercise Paperclip provisioning/checkout → SVE creation/lease → inference
→ immutable artifact → review callback and estimated cost events; scoped Hermes
→ gateway accounting; callback idempotency; checkout refusal; interrupted jobs;
strict configs; private routing; family independence; missing quorum; auth;
context/output limits; 429-only retry; malformed usage and buffered SSE.

Ledger tests cover concurrent reservations, persistent task/global limits,
unknown restart charges, rejection release, duplicate settlement and scope locks.
Rust tests cover required hard-gate failures and existing statistical non-regression.
Backup test refuses an incomplete checksum manifest before database access.

## Not executed in this build environment

No Docker daemon or live PostgreSQL server was available. Image builds, embedded
Paperclip boot/login, real Hermes tools, migrations against a running DB,
backup/restore, Ansible targets and Mac inference require deployment validation.
No paid provider calls were made. HTTP fixtures do not mean these services ran here.

## Verify your deployment

```bash
./colony.sh up
./colony.sh models-pull       # managed local Ollama; otherwise pull on model host
./colony.sh doctor --live
python3 scripts/live_smoke.py
./colony.sh paperclip-provision --dry-run
./colony.sh paperclip-provision
```

Live smoke requires a private digestor model and runs actual inference, verifies
idempotency/artifacts and refuses worker approval plus human approval without
evidence. It leaves a review task for inspection. For API-only, provide a private
smoke route first or separately authorize an external test with a small budget.

Then assign a small Paperclip builder issue; inspect its task, hashes, candidate
files and in_review status. Execute project tests, upload evidence, check human
acceptance. Try duplicate heartbeats/restarts on staging. Test each provider with
non-sensitive content and explicit limits. Perform backup + restore-test and a
full isolated Paperclip/Hermes recovery boot.
