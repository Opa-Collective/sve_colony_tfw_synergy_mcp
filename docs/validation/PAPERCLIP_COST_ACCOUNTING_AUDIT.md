# Paperclip cost accounting audit

Date: 2026-10-13. The initial inspection was read-only; the verified fix was subsequently deployed to HermesAI and accepted against the live Paperclip API.

## Finding

Paperclip showed `$0` because only `Bridge.run()` exported cost events. Hive work uses `hive_autopilot()` and never called `POST /api/companies/:companyId/cost-events`. The task-scoped gateway ledger retained the usage, including CLI-created missions that have no Paperclip issue.

Live evidence before the fix:

- Paperclip company summary: `spendCents=0`.
- SVE ledger: 229 charged calls and an operator-coefficient total of `$2.981197025`.
- DeepSeek direct: 79 charged calls, `$1.3000398`.
- DeepSeek through OpenRouter: 45 charged calls, `$0.356273605`.
- Managed Hermes configurations point to `http://integration:8090/v1`; these calls did not bypass the task-scoped gateway.

The ledger numbers are budgeting estimates, not provider invoices. They prove that `$0` was an export failure, not zero observed use.

## Contract

Every terminal task now has one typed accounting state:

| State | Meaning | Paperclip projection |
| --- | --- | --- |
| `PRICED` | metered API usage has a configured USD coefficient | `reported`, nonzero cents |
| `UNPRICED` | a call exists but its model/price mapping is absent or unusable | `unpriced`, zero placeholder |
| `BYPASS` | an inference task completed without a gateway ledger observation | `unpriced`, zero placeholder |
| `ZERO_VERIFIED` | non-LLM work, included subscription use, or declared free use has zero per-call metered charge | `reported`, zero cents |

Missing accounting is never silently converted to verified zero. `budget_estimate_usd` remains separate from per-call metered cost for subscription/free routes.

## Change

- Direct Paperclip tasks and Hive missions use the same cost classifier/exporter.
- CLI-created Hive missions are exported at company level without manufacturing
  an `issueId`; Paperclip-origin missions retain their real issue attribution.
- Terminal Hive missions already marked `reported` are backfilled once.
- Successful billing codes are retained in the immutable mission journal; retries skip them.
- Paperclip's pinned schema only supports `reported|unpriced`, so the full four-state value is retained locally and encoded in `billingCode`/`biller` on export.
- Unknown model aliases no longer crash reporting.

Paperclip itself does not enforce `billingCode` uniqueness. A process crash after a successful POST and before the local journal mutation can duplicate that one event; eliminating this final window requires upstream idempotency support.

## Verification

```bash
.venv/bin/python -m unittest tests.test_cost_accounting -v
.venv/bin/python -m unittest tests.test_runtime.IntegrationTests.test_paperclip_to_colony_to_model_and_back -v
.venv/bin/python -m pyflakes sve_runtime/cost_accounting.py sve_runtime/paperclip.py tests/test_cost_accounting.py tests/test_runtime.py
```

Expected: 6/6 accounting tests pass, the direct Paperclip integration test passes, and pyflakes is silent.

## Live acceptance

- Full local suite: 194/194; full pyflakes: clean.
- HermesAI deploy: 25 tasks OK, zero failures; `doctor --live`: all checks OK.
- Backfill: 140 completed Hive tasks, 151 task/model records, zero export errors.
- States: 47 `PRICED`, 79 `ZERO_VERIFIED`, 25 `BYPASS`, zero observed `UNPRICED` records.
- Priced ledger value: `$2.919688605`; Paperclip projection: `316` cents because each event is rounded up to whole cents.
- Paperclip DeepSeek totals: 146 cents direct plus 42 cents through OpenRouter.
- Two subsequent autopilot cycles retained exactly 151 billing codes and 316 cents: no duplicate export.

## Deployment and reconciliation

1. Run the full local suite and regenerate `SHA256SUMS`.
2. Deploy through `../devops/fleet colony`.
3. Let one `hive autopilot` cycle run; it backfills completed task costs from all Hive missions lacking their billing codes.
4. Compare `./fleet cli operations` with Paperclip's company cost summary. Hive work appears in the company total; only issue-origin work receives an `issueId`. Unrelated non-Hive goal/API calls remain ledger-only.
5. Inspect any `UNPRICED` or `BYPASS` record before accepting the reconciliation.
