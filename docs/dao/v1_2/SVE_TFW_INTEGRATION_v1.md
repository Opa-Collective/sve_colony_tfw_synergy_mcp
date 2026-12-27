# SVE × TFW runtime contract

TFW origin: Sanzhar Aubakirov, https://github.com/saubakirov/trace-first-starter, MIT. Primary SVE integration license: SVE Meta-License v5.5. The new adapter binds TFW continuity to the existing SVE runtime instead of simply shipping a renamed template pack.

## One owner for each kind of state

| State | Authority |
|---|---|
| Human purpose, bounded plan, approval epoch, trace lifecycle | Integration cell `traces/tfw.sqlite3` |
| Work execution, leases, candidate status, final SVE decision | Colony PostgreSQL API |
| Candidate/evidence bytes | SVE content-addressed artifacts |
| Money reservations and observed usage estimates | Existing integration budget SQLite ledger |
| Human-readable exported files | Read-only projections, never new authority |

These are different facts, not competing status boards. Native TFW Full uses task-local `status.md`, Git epochs and immutable journal files. This adapter deliberately uses transactional SQLite snapshots, hash epochs and append-only hash-chained events, with compressed HL/TS/RF/REVIEW exports. It does not claim to implement native Full's entire routing spine, Git VALUE/LOC accounting, all artifacts or migrations. The native upstream is preserved unchanged under `third_party/`.

## Lifecycle

`TS_DRAFT` contains goal/value, owner, constraints, acceptance criteria, verification plan, stop conditions, alternatives, unknowns and executable packet. Draft creation performs no model call and does not enqueue a task. Human approval freezes the plan, packet digest and public-configuration/policy digest, then idempotently submits the task UUID.

Worker startup checks that the stored approval exists, the execution packet exactly matches it and the config epoch has not changed. One transactional start wins. `ONB` means work actually began. Worker result becomes `RF`, with its exact artifact digest; errors become `BLOCKED`. No task automatically repeats a started candidate after a crash.

Evidence must name both frozen-plan and candidate SHA-256, include existing artifact references, rationale, explicit pass/fail gates, a check kind and an environment. `gate` means a controlled check; `environment` means an actual-environment claim. The service downloads referenced bytes and verifies checksums. A hash proves identity, not factual truth. Human verification must assess whether the logs actually establish the claim.

A separate review reads candidate/evidence and records approve/revise/reject. It cannot cite an unrecorded evidence reference; its evidence-set digest is recorded. New evidence clears earlier reviews. `REV` means review exists, not human acceptance. `accept` requires the owner, positive current review, required gates and configured environment evidence. It verifies the SVE candidate identity, attaches actual artifact references using the transient human credential, records the SVE decision, then marks `DONE`. Acceptance records authority; it does not execute a merge, deployment or external actuator.

Negative/rejected/error traces remain retained. Durable knowledge remains a candidate; reviewed knowledge consolidation is a separately authorized operation. Work that needs revision creates a new bounded trace citing the predecessor instead of rewriting a frozen plan or replaying paid inference silently.

## API and CLI

All `/v1/tfw` routes require `COLONY_HUMAN_TOKEN`. Gateway/worker/Paperclip credentials cannot approve or create authority. The integration process retains only the token's verifier hash. Actor/owner/reviewer names are declared attribution: a shared human credential is not proof of distinct named people. The executor address is recorded by the service; that same address cannot review itself.

| Method/path | Operation |
|---|---|
| GET `/v1/tfw` | Last 200 trace summaries |
| POST `/v1/tfw/create` | Exactly `plan` and `packet`; draft only |
| GET `/v1/tfw/{id}` | Full selected task state and digests |
| POST `/v1/tfw/{id}/approve-plan` | Freeze authority and idempotently submit |
| POST `/v1/tfw/{id}/amend` | Edit a draft plan only |
| POST `/v1/tfw/{id}/evidence` | Subject-bound artifact-backed pass/fail observations |
| POST `/v1/tfw/{id}/review` | Separate current review |
| POST `/v1/tfw/{id}/accept` | Human-owned acceptance and SVE decision |
| POST `/v1/tfw/{id}/quarantine` | Block a returned candidate and record SVE quarantine |
| POST `/v1/tfw/{id}/reject` | Retain trace and reject eligible SVE task |
| POST `/v1/tfw/{id}/recover` | Reconcile an already returned SVE result after interrupted local recording |
| GET `/v1/tfw/{id}/export` | Checksummed portable files and journal |
| GET `/v1/tfw/{id}/economics` | Approved task budget and ledger usage estimates |

Mutation bodies include `actor` and `expected_revision`. Conflicting/stale writes fail; they never silently merge. See `trace_cli.py` for input files and `examples/tfw/` for document shapes. The CLI reads the current revision before a write, and requires the evidence file's exact candidate/plan identities instead of guessing what old logs apply to.

## Paperclip

An issue/role has a stable external trace key. Its first valid heartbeat performs normal assignment checks/checkout, registers a draft and returns blocked without model execution. The owner can amend/approve the draft; a later authorized heartbeat runs the stored approved packet. A changed title/description/data class/linked result invalidates execution. A returned/started trace is not inferred to be permission for another heartbeat to perform new work.

## Restart and failure boundary

SQLite writes, plan freezing and journal append share a transaction. Historical plans/events reject UPDATE/DELETE. Hash-chain verification detects ordinary corruption on export; it is not a cryptographic guarantee against a compromised host administrator.

PostgreSQL and SQLite have no cross-database atomic commit. If SVE records completion before local `RF`, `recover` imports that exact stored result without a model replay. If SVE acceptance commits before local `DONE`, repeat `accept` verifies the same task/candidate and reconciles the record. A failure during approval submission leaves the frozen plan: retry approval at its current revision to submit the same UUID. A rejected/cancelled remote task can similarly be reconciled. An interrupted execution without a returned result remains an explicit investigation/new-work case.

The serving cell is the authority for its trace. Independent stores on multiple workers are not a supported federation. Backup includes the integration state, but a real recovery drill remains required. Human direct access to the core API is retained as existing operator authority; default CLI/UI direct approval routes guide trace tasks through TFW. A future signed cross-service certificate could enforce the same contract for every external operator/API client.
