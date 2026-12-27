# Paperclip / Hermes contracts

Paperclip uses the official `http` adapter configured through its API. It posts
`runId`, `agentId`, `context` and the configured `sveRole` to `/paperclip/heartbeat`.
The exact private callback origin is allowed on the Paperclip host.

The bridge authenticates the callback, verifies the registered agent/company and
assignment, then checks out the issue. A 409 checkout stops execution. The SVE
task UUID is deterministic for issue+run and reserved from the ordinary worker queue.
Leases renew; completion checks live ownership. The HTTP request stays open while
execution/callbacks run, preserving Paperclip's current-run ownership checks.

Issue `todo/backlog/in_progress` → checked-out → SVE result → Paperclip `in_review`
or `blocked`. Review/terminal issues do not start another candidate merely because
a periodic wake fires. A repeated run ID returns its saved job result. A changed
payload for that run ID returns an idempotency conflict.

Managed Hermes instances have isolated persistent homes and workspaces. The worker
chooses a model alias, binds that instance's gateway credential to the current task,
then calls Hermes `/v1/chat/completions` with explicit `provider: custom` and `model`.
The custom provider points to SVE's budgeted gateway → LiteLLM → the actual provider.
Hermes inference without an active task is refused. One active run per instance
keeps task accounting distinct; dedicated instances should not handle unrelated chat concurrently.

The two default instances support terminal/file/todo and file/todo respectively.
Their internet egress is disabled with Docker internal networking. `allow_internet`
opts an instance into the default network. Web/image/search tool providers need
their own Hermes configuration and credentials; inference providers do not supply them automatically.

Link an existing candidate to a Paperclip reviewer using a description line:
`SVE_SOURCE_TASK_ID: <uuid>`. The bridge retrieves the saved candidate/provenance
and records its builder family. Private sources remain private. Without an
independent eligible model the verifier quarantines; it does not label a same-family call independent.

Native SVE Goal tasks continue to use the same worker and artifact path. They are
visible in the SVE UI. They are not automatically mirrored as extra executable
Paperclip issues, which would duplicate queue ownership.

Estimated cost events are grouped by model and marked with billingCode
`sve-estimate:<task-id>` and an estimate biller label. These values apply the YAML
operator coefficients and may exceed the actual provider invoice. Error statuses
from cost reporting are retained in the heartbeat job result; the SVE ledger remains available.

Provider keys stay on LiteLLM. Callback agent keys stay on the bridge. Human keys
stay on the core/operator side. Neither a Paperclip `done` status nor a successful
Hermes response produces an acceptance certificate or canonical deployment.
