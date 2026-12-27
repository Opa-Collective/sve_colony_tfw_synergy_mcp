# v1 configuration

`config/colony.yaml` is the only deployment/routing authority; `.env` contains secrets. Version is strictly `1.0.0`. Do not merely rename an old config: follow the migration document. Three complete examples have all primary settings for providers, aliases, roles, data classes, Paperclip/Hermes pins and APIs, ports, worker leases, budgets, review, Food, maintenance and nodes.

```yaml
tfw:
  enabled: true
  require_approved_plan: true
  require_environment_evidence: false
  task_prefix: SVE
  default_owner: human-operator
```

| Setting | Meaning |
|---|---|
| `enabled` | Activate durable TFW task authority and human-operated routes. Explicit `false` selects the retained v0.9-style delivery path. |
| `require_approved_plan` | Must be `true` when TFW is enabled; workers fail closed without a stored approval. |
| `require_environment_evidence` | Requires a separately classified actual-environment evidence entry before acceptance. Controlled tests alone do not satisfy this flag. Environment identity is a human-attested claim requiring real logs. |
| `task_prefix` | Uppercase alphanumeric prefix for portable trace labels. HTTP identity remains a UUID. |
| `default_owner` | Declared owner attribution for goal/Paperclip drafts; a name does not authenticate a person. |

Set `colony.required_gates` to the assurance appropriate to the chosen workload *before* creating/approving tasks. The default is for research/software changes. A report task should use an explicitly chosen relevant gate set instead of falsely asserting unit-test or scientific-reproduction PASS. Positive/negative results are recorded as they occur. A changed configuration invalidates previously approved authority; make a new bounded trace.

Do not enable legacy `agent`, `worker`, `consortium`, `code-agent` profiles with TFW: these old workers do not own its trace contract, so configuration rejects the combination. Use the integration worker. One active integration cell owns SQLite state; do not distribute the same queue among unrelated TFW stores. Mac/Linux inference nodes are supported as model backends, not as a tested multi-writer trace federation.

The integration container stores only `TFW_HUMAN_TOKEN_SHA256`, never the actual human token. It forwards the actual human credential transiently for an explicitly human-authorized acceptance/rejection. Hermes, providers and compatibility workers receive neither. Preserve the integration state directory in backup; v1 includes its traces in the existing quiesced backup archive.

The existing detailed setting reference `CONFIGURATION_v0_9.md` remains useful for unchanged provider/deployment settings; this document and v1 YAML control the new version, authority and profile behavior.
