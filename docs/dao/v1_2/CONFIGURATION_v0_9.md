# Configuration v0.9

`config/colony.yaml` is the authoritative settings file. `init` copies the example
only when absent; `render` compiles it. The `.env` file stores concrete secrets.
YAML duplicate/unknown keys, invalid prices, routes, ports and trust-domain keys fail validation.

| Section | Effective settings |
|---|---|
| deployment | Compose project/profiles, private host publication, service ports, image pins, state/projects directories, Linux inventory nodes |
| colony | Internal/container vs host/CLI URLs, lease/poll timings, worker identity/roles, required evidence gates |
| paperclip | Source pin, managed/external URLs, deployment mode/exposure, callback, company, roles, heartbeat timeout, monthly budgets and estimated cost reporting |
| hermes | Source pin, turn/parallel/terminal limits, per-instance model/key names, tools, memory and network access |
| gateway | LiteLLM upstream, host/container URLs, context/body/output limits, concurrency, timeouts and 429 retries |
| providers | Provider protocol, enabled flag, API base and credential environment variable |
| models | Logical alias, concrete model ID, underlying family, data class, budget coefficients, context capacity |
| roles | LLM vs Hermes runtime, ordered eligible models, complexity overrides, instance, task cap and verifier independence |
| review | Reviewer pool, minimum independent families, advisory acceptance fraction and blind adjudicator |
| budgets | UTC day/month/task/call caps, call count, inflight cap and conservative uncertain-usage accounting |
| autonomy | Human authority, source privacy class; task spawning is disabled in this integration |
| food | Optional indexing profiles, model/embedding/Qdrant URLs and task-creation switches |
| maintenance | Backup location, retention of successful v0.9 backups and offsite-copy requirement |

Generated files:

- `docker-compose.yml`: compiled deployment; direct edits are overwritten.
- `runtime/*.env`: scoped container credentials, Compose raw env format (>=2.30).
- `runtime/litellm.yaml`: enabled provider translations; no plaintext provider keys in YAML.
- `runtime/paperclip/agents.json`: agent callback registry, keep private and back up.
- `runtime/inventory.yaml`: Linux nodes from `deployment.nodes`; macOS is attached manually.
- `data/hermes/<instance>`: separate config, secrets, memory/session state and workspace.
- `config/models.yaml`, `consortium.yaml`, `food_pipeline.yaml`: compatibility files for the seed tools.

Keep project-specific statistical policies in `config/gates.yaml`, maintenance
rules in `config/maintenance.yaml` and repository definitions in `config/projects.yaml`.
These are deliberately separate scientific/project specifications, preserved from v0.5.
The new integration runtime does not execute model-proposed task spawning.

Routing skips disabled providers and preserves the task data class. A private task
cannot fall through to an external API. Runtime failures are quarantined; only
explicit HTTP 429 rejections are retried. `complexity_routes` replaces a role's
ordered pool for a matching `trivial|low|normal|high|extreme` complexity.

Input admission uses a rough bytes/3 context estimate; the actual tokenizer/backend
enforces context capacity. Cost reservations use the larger UTF-8 byte upper bound.
Unknown or interrupted billing is charged conservatively, never silently reset.
An external/shared Hermes must use the generated inference gateway and dedicated
instance token for its calls to be included in task budgets.

Gateway chat requests support tools, strict output token limits and buffered SSE.
Streaming emits the completed result and preserves tool calls; token-by-token
latency streaming and OpenAI Responses endpoints are not implemented here.

Use `up` after edits: the config fingerprint causes affected integration/model
containers to be recreated even when only routing settings change.
