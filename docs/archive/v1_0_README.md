# SVE × TFW Synergy v1.0.0

**A self-hosted research/software workbench combining Systemic Verification Engineering (SVE) with Trace-First Workflow (TFW).** Human intent becomes an approved, immutable plan; bounded workers return candidates; artifact-backed checks, a separate review and human acceptance preserve continuity. This release builds on SVE Colony Seed v0.9.0. It is an independent integration, not an upstream TFW release.

SVE architecture/origin: **Dr. Artiom A. Kovnatsky**. TFW methodology and included starter: **Sanzhar Aubakirov**, [trace-first-starter](https://github.com/saubakirov/trace-first-starter), MIT, supplied version **3.8.1**.

Primary license: **SVE Meta-License v5.5** — full operative working copy in [LICENSE](../../LICENSE), canonical signed instrument at [SVE registry](https://zenodo.org/communities/sve). TFW originals retain their MIT notices and permissions. See [third-party notices](../../THIRD_PARTY_NOTICES.md) and [license review](../dao/v1_2/LICENSING_v1.md).

Current start in Russian: [START_HERE_RU.md](../../START_HERE_RU.md). Historical comparison: [COMPARISON_RU.md](../dao/v1_2/COMPARISON_RU.md). Historical adapter contract: [SVE_TFW_INTEGRATION_v1.md](../dao/v1_2/SVE_TFW_INTEGRATION_v1.md). Validation scope: [TEST_REPORT_v1_1.md](../dao/v1_2/TEST_REPORT_v1_1.md).

## What runs

- Rust/PostgreSQL Colony: tasks, fenced leases, artifacts, evidence and human decisions.
- Self-hosted Paperclip: company/agent provisioning, validated HTTP heartbeats, assigned issues, advisory callbacks.
- Self-hosted Hermes builder/researcher: private candidate workspaces, read-only projects and scoped model access.
- Local Ollama or explicitly enabled DeepSeek, Anthropic, OpenAI and OpenRouter through a persistent budget gateway.
- New TFW runtime adapter: frozen purpose/scope/policy before execution; durable task-local trace; candidate/evidence identities; separate review; human acceptance; portable exports and task cost observations.

Everything deployable is configured in `config/colony.yaml`. Secrets stay in `.env`. Three complete presets cover default Contabo/local inference, API-only inference and a Mac inference node. Provider prices are operator budgeting coefficients; they are not current quotes or invoices.

## First boot

```bash
./colony.sh init
# Edit config/colony.yaml and .env; choose providers and the deployment profile.
./colony.sh validate
./colony.sh doctor
./colony.sh up
./colony.sh models-pull
./colony.sh paperclip-provision --dry-run
# After Paperclip board login, set PAPERCLIP_BOARD_TOKEN locally:
./colony.sh paperclip-provision
```

Linux needs Docker Engine and Compose v2.30+; Python tooling needs 3.11+ and the pinned requirements. Actual service boot, provider access and resource limits must be exercised on your target. Port exposure defaults to loopback: use SSH/VPN. A local deterministic demonstration needs only Python/PyYAML:

```bash
./colony.sh test
python3 scripts/synergy_demo.py --output demo-output
```

The demo uses real local HTTP and SQLite with explicit simulated Colony/model/human backends. It does not use Docker, a real LLM, paid APIs or your production credentials.

## Bounded work

```bash
./colony.sh goal examples/goals/phase_svd.yaml
./colony.sh tfw status TRACE_UUID
./colony.sh tfw approve-plan TRACE_UUID
# Worker returns a candidate; status now gives its exact hashes.
./colony.sh tfw evidence TRACE_UUID evidence.yaml
./colony.sh tfw review TRACE_UUID review.yaml
./colony.sh tfw accept TRACE_UUID 'Purpose, candidate and evidence checked'
./colony.sh tfw economics TRACE_UUID
./colony.sh tfw export TRACE_UUID ./exports
```

Do not treat the Phase-SVD goal as a delivered algorithm or benchmark. Supply the real project and inputs. v1 supports a bounded task per trace, not automatic execution of every role in a goal's `workflow` list. Create explicit next tasks and cite prior results.

## Contract limits

This adapter realizes TFW principles through an authenticated service and SQLite, with content-hash approval epochs. It does **not** claim byte/schema compatibility with native Git-based TFW Full tasks. The supplied upstream tree is preserved unchanged in `third_party/trace-first-starter-master/`; compressed exports disclose the adaptation and are read-only.

TFW freezes the public configuration digest with the plan. Changing providers, routes, policies or gates invalidates pending authority; open a new bounded trace. New evidence invalidates the prior review. A human credential controls approval/review/acceptance; actor names provide attribution, not independently authenticated personal identities. Recorded gates and hashes cannot prove scientific truth.

The SLE preprint is the larger architectural program. v1 does not implement its Wasm host ABI, live traffic shadow forks, production-state CAS promotion, signed commit certificates, irreversible-effect escrow, physical actuation, P2P federation or host HA. Candidate project sources remain read-only, and acceptance records a decision rather than merging or deploying code. Hermes containers are not a hostile-code security proof.

One active integration cell owns a trace database. Remote Macs/Linux machines can supply private inference; multi-cell scheduling, federation and fleet-global budgets remain future work. Read `docs/TEST_REPORT_v1.md` before relying on a live deployment.
