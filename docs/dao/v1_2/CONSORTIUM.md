# Multi-model Consortium and Human Gate

v0.9 uses review/roles settings in config/colony.yaml, a distinct human token
and required hard evidence. Legacy executor details below are preserved as design
context; see INTEGRATIONS_v0_9.md and START_HERE_RU.md for current commands.

## Principle

The consortium is an **independent-review ensemble**, not a majority-vote truth oracle.

1. Reviewers run independently and do not see each other's answers.
2. One effective vote is counted per **base-model family**. A model reached through OpenRouter and the same model reached directly are not independent families.
3. Every reviewer returns structured objections, missing evidence, and a falsifier.
4. Executable/statistical hard gates dominate all model opinions.
5. A separate `adjudicator` model receives **anonymized** reviews and synthesizes disagreement. It may recommend; it cannot promote.
6. v0.2 defaults to a **human click for canonical decisions**. The UI shows the panel, disagreement, hard-gate status, and adjudicator summary.
7. High-risk, critical, self-modifying, security, or disagreement cases always require human review.

A strong Claude model is a reasonable mapping for the logical `adjudicator` alias, but the kernel deliberately does not hard-code Claude. If a future model is better, change the mapping, not the constitution.

## Why not simple voting?

Correlated models can repeat the same error. Five API endpoints are not five independent witnesses when they resolve to the same base model. The panel therefore deduplicates by `provider_family` and treats disagreement as a reason to inspect evidence rather than average it away.

## Suggested default panel

- reviewer A: strong OpenAI-family model
- reviewer B: strong Anthropic-family model
- reviewer C: DeepSeek-family reasoning model
- reviewer D: Kimi/Moonshot-family model
- adjudicator: strongest synthesis/review model you trust (often Claude, but configurable)

A local model can participate in low-cost reviews, but should not be counted as an independent high-stakes witness merely because it is local.

## Human decision packet

The UI presents:

- objective and risk;
- hard-gate status;
- vote distribution;
- disagreement entropy;
- all critical objections;
- adjudicator recommendation;
- unresolved disagreements / requested tests;
- Approve / Quarantine / Reject buttons plus rationale.

Human approval is an **authority event**, not proof that the candidate is correct. Downstream promotion/deployment policy may require additional certificates.
