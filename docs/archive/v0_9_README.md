# SVE Colony Seed v0.9.0

Self-hosted research-to-software foundry with Paperclip task management,
NousResearch Hermes tool agents, a budgeted LiteLLM gateway, Rust/PostgreSQL
provenance, optional Food Intelligence and human evidence gates.

**Current start: [START_HERE_RU.md](../../START_HERE_RU.md).**

```bash
./colony.sh init
# Edit config/colony.yaml; add enabled providers' keys to .env.
./colony.sh up
./colony.sh models-pull
./colony.sh doctor --live
```

The default setup uses local Qwen through Ollama. External API providers are
configured but disabled until the operator enables them and supplies credentials.
The first build fetches and verifies pinned Paperclip/Hermes source commits.
Docker Engine, Compose >=2.30, Git and Python >=3.11 are required on the Linux host.

| Component | Responsibility |
|---|---|
| Paperclip | Company, roles, issues, assignment wakes, review status, estimated costs |
| Hermes | Isolated builder/researcher tool execution in candidate workspaces |
| Integration service | Durable heartbeats, task leases, scoped inference, budgets, callbacks |
| LiteLLM | Provider protocol translation: OpenAI, Anthropic, DeepSeek, OpenRouter, Ollama/custom |
| Rust + PostgreSQL | Tasks, immutable artifacts, provenance, gates and human decisions |
| Optional Qdrant + Food | Original-preserving indexing, retrieval, digestion and contradictions |

## v0.9 behavior

- `config/colony.yaml` controls deployment, URLs, providers/models, role runtimes,
  complexity routes, budgets, privacy class, review quorum and operations.
- Complete presets cover local VPS, API-only and private Ollama on Mac.
- Secrets are separate by trust domain. Agents do not receive the human key or
  provider keys. Hermes uses dedicated role keys and an internal Docker network.
- Paperclip's HTTP adapter calls the bridge; the bridge checks out an assigned
  issue, creates/leases its SVE packet, executes it and updates Paperclip to
  `in_review` or `blocked` with the artifact SHA-256.
- Repeated heartbeat run IDs reuse the saved result. Interrupted tool jobs are
  not automatically re-executed. Ambiguous inference charges remain reserved/charged.
- Direct LLM roles and Hermes roles share global/day/month/task/call limits.
  Only explicit rate-limit rejections are retried; privacy is preserved when routing.
- Cost values use operator budgeting coefficients, **not provider invoices**.
  Optional Paperclip cost events are identified by `sve-estimate:<task-id>`.
- Reviewer independence is based on the underlying model family, including reseller aliases.
- Approvals require a distinct human token and all required evidence gates.
  An approval records a decision; it does not merge code or deploy automatically.

## Operations

```bash
./colony.sh paperclip-provision --dry-run
./colony.sh paperclip-provision
./colony.sh goal examples/goals/phase_svd.yaml
./colony.sh operations
./colony.sh validate
./colony.sh test
cargo test --workspace --locked
```

Paperclip provisioning needs a board API token obtained after the operator logs
in. See the Russian guide for the exact CLI sequence.

## Reading map

- [Configuration](../dao/v1_2/CONFIGURATION_v0_9.md)
- [Paperclip / Hermes integration](../dao/v1_2/INTEGRATIONS_v0_9.md)
- [Contabo, Mac and Linux nodes](../dao/v1_2/DEPLOYMENT_v0_9.md)
- [v0.5 migration and rollback](../dao/v1_2/MIGRATION_v0_9.md)
- [Security and authority](../dao/v1_2/SECURITY.md)
- [Verification scope](../dao/v1_2/TEST_REPORT_v0_9.md)
- [Upstream contracts and pins](../dao/v1_2/UPSTREAM_SOURCES.md)

The v0.5 Food/Janitor/project tools and three original SQL migrations are preserved.
Earlier start documents are archived under `docs/archive`; this guide supersedes them.

> Agents may read, debate, build and simplify. Evidence may certify. Human/policy
> grants canonical authority. Originals and negative results are never replaced by summaries.
