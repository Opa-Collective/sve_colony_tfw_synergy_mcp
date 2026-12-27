# v1.1 validation / 04.10.2026

Build: SVE × TFW Synergy v1.1.0, Linux x86_64 / Python 3.12. Runtime pins: PyYAML 6.0.3, Wasmtime 49.0.0, cryptography 50.0.2, pypdf 6.19.0, cffi 2.1.1, pycparser 3.0. Detailed logs are in docs/validation/.

| Check | Result / actual scope |
|---|---|
| Python suite | 90 tests; config/privacy/budget/provider/Paperclip/trace plus actual Wasm/materials/crypto/CAS/escrow cases |
| Rust workspace | 4 tests pass; offline locked compile; external Cargo dependencies unchanged |
| Wasm | Real module execution/input-length computation; no imports/WASI; fuel-loop termination, memory/ABI/bounds/errors, wall-time handling and environment stripping |
| Materials | Dialogue originals, PDF parsing, ZIP members, hybrid privacy, traversal/symlink/bomb/page/size limits, forged envelope and blob corruption |
| Supplied preprint | Actual uploaded 47-page PDF parsed by bounded pypdf process; original hash preserved, text excerpt capped at 128 KiB with explicit truncation notes |
| Authority | Approval/epoch/packet/result integrity, review/evidence scope, one-start authority, immutable journal, stale head rejection, unique no-op branch identity, signed promotion/certificate/key pin |
| Effects | Held before acceptance, frozen connector grant, one concurrent claim, no repeated dispatch, ambiguity/retry/cancel, interrupted claim recovery, receipt/journal tamper detection, prior-outbox blocking |
| Failure reconciliation | Injected local failure after task API acknowledgement: no local head/outbox escape; retry reconciles same completed task and releases once |
| Executable demo | Real Wasmtime/SQLite/Ed25519/PDF/ZIP and one loopback HTTP receiver action; fixture task API/participants; zero model/paid API/external effects; offline exported capsule replay passes |
| Presets | Default/Contabo/API-only/mac-inference: clean init, validate, Compose all-profile config and secret-domain checks pass |
| Syntax | Python compileall, shell syntax and inline UI JavaScript syntax pass |
| Licensing/source | Exact SVE v5.5 Git blob a717563ff4f3c9996a6f6de783e190a6fed6239d; all 139 supplied TFW files byte-identical; original SQL unchanged |
| Packaging | Secret/state/dependency-cache exclusions, SHA256SUMS, ZIP CRC and clean-extraction demo/config checks |

The Python integration suite uses real HTTP/SQLite and explicit loopback Colony/Paperclip/model fixtures. It does not simulate an independent cryptographic human identity: writer names are attribution under a shared human credential. The local effect receiver records an HTTP request, not a real publication or provider invoice. Fault injection prints one expected redacted RuntimeError event.

Not performed: real Docker daemon/container boot; actual PostgreSQL integration runtime; real Contabo deployment/network/SSH; provider credentials/paid model calls; native Paperclip/Hermes boot; service backup/offsite/restore boot; remote receiver idempotency acceptance; independent security audit; domain/scientific benchmarks. Compose config parsing is not a container execution test. A local signature is not external-witness certification.

The artifact is a tested single-cell P0 release. Production readiness for a specific environment is established by staging boot, actual environment evidence, receiver contract verification and human acceptance there. The supplied Contabo preset and live_acceptance_v11.py make that step concrete; the build does not mark it as completed.
