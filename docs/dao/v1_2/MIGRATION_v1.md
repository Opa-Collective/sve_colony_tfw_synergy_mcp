# Migration from SVE Colony v0.9.0

1. Quiesce the old worker/services and create/verify a backup. Preserve its release, task/artifact history and secrets. Do not start old and new workers simultaneously on the same queue.
2. Unpack v1 into a separate directory. Use the v1 YAML as the base; transfer actual provider URLs, node topology, aliases, budgets and ports deliberately. Keep `version: 1.0.0` and the complete `tfw` section.
3. Copy the old `.env` privately if credentials should persist; `init` preserves valid keys. Preserve data/runtime/Paperclip registries through the documented restore/deployment procedure. Historical database migrations 0001–0003 remain unchanged; no task/artifact history is rewritten.
4. `./colony.sh init`, `validate`, `doctor`; inspect `render` output and scoped secrets before bringing up services. Use only the integration worker for TFW tasks.
5. Existing queued v0.9 packets have no approved TFW plan. They are refused before model execution by v1's integration worker; they must be deliberately registered as new bounded goals, citing predecessor task/result hashes. Do not manufacture retrospective approvals for already executed work.
6. Finish old Paperclip candidates explicitly. For new issues, the first heartbeat creates a blocked TFW draft; inspect/approve it and wake the assigned agent again. Do not assume periodic heartbeats create new approved work.
7. Run the live smoke after actual boot; exercise backup/restore and a provider-exit drill. v1 test fixtures are not substitutes for those observations.

v1 keeps the task/HTTP/artifact core and all original source-ingestion machinery. It changes `goal` from immediate submission to draft-plan registration, adds TFW APIs and freezes policy epochs. Human resolution can safely reject/quarantine pending or quarantined tasks; approval still requires a returned `needs_human` candidate and required gates. Code acceptance still does not merge/deploy.

TFW source version 3.8.1 is supplied as a read-only reference. This is a declared runtime adaptation, not the native TFW updater/install path; do not apply native project migrations blindly to its SQLite database or read-only exports.
