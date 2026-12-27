# SVE Colony Seed v0.9.0

Release date: 2026-10-04. This is the v0.5 seed extended for self-hosted
Paperclip, NousResearch Hermes and role-specific local/API inference.

Included:

- Rust core/API/types/worker/CLI, locked dependencies and additive migration 0004.
- Python integration service: durable Paperclip jobs, checked-out issues, live
  leases, Hermes scoping, privacy routing, atomic budgets and artifact callbacks.
- Complete YAML presets: local VPS, API-only and private Mac inference.
- Generated Compose specification; pinned upstream source fetch/build workflow.
- Food originals/provenance, statistics, project gates and legacy tools.
- Separate human evidence/decision credentials, independent-family review.
- Linux Ansible deployment, backup/restore checks and real-deployment smoke script.
- Russian start guide, deployment/migration/security/upstream/test documents.
- 32 Python contract/unit tests and 3 Rust unit tests.

Not bundled: credentials, live application state, model weights, Docker images,
compiled targets or third-party vendor source trees. Init generates secrets;
up fetches/verifies pinned sources and builds; models-pull downloads managed models.
SHA256SUMS.txt covers every release file except the checksum list itself.

Verification scope and remaining live checks are in docs/TEST_REPORT_v0_9.md.
Original v0.5 start/architecture documents are preserved in docs/archive.
