# Architecture

## Four coupled DAGs

```text
KNOWLEDGE DAG      SOFTWARE DAG       EXECUTION DAG      EVIDENCE DAG
idea               crate              job                claim
  ↓                   ↓                 ↓                  ↓
hypothesis          package           subjob              test
  ↓                   ↓                 ↓                  ↓
spec               product           result          reproduction
                                                           ↓
                                                       certificate
```

Every edge should be recoverable through stable identifiers and hashes.

## Stigmergic task market

Agents do not need to chat with one another. They coordinate by changing a shared durable medium:

```text
food → typed claim → task → lease → artifact/run → verifier → gate → certificate
                                                ↘ quarantine / residual
```

The scheduler may rank work using pheromone-like priority, but **priority never certifies truth**.

## Trusted core

The trusted core should remain smaller than the replaceable ecosystem around it:

```text
Trusted:
  identity / hashes / event trail / leases / gate policy / certificates

Replaceable:
  UI / LLM provider / embedding model / parser / scheduler heuristic /
  worker implementation / vector DB / search index
```

## Statistical non-regression gate

For a metric m, define degradation so that positive values are worse. For lower-is-better metrics:

`d = (candidate - baseline) / |baseline|`

For higher-is-better metrics:

`d = (baseline - candidate) / |baseline|`

Bootstrap the degradation distribution. A hard metric passes only when the one-sided upper confidence bound is below the configured non-inferiority margin. If evidence is insufficient or inconclusive, status is **QUARANTINE**.

This answers only “do we have evidence that the candidate is not materially worse on this measured metric?” It does not answer “is the algorithm correct?” Correctness requires independent invariants/tests/oracles.

## Self-building

The repository may ingest itself as food, but agents cannot directly promote changes to the trusted kernel. A kernel change follows:

```text
proposal → branch → tests → independent verifier → statistical gate → human certificate → promotion
```

## v0.2 deliberation / authority path

```text
candidate + evidence
      |
      +--> hard executable/statistical gates ----FAIL----> QUARANTINE
      |                         |
      |                        PASS
      v                         v
independent blind reviewers from distinct base-model families
      |
      v
anonymized adjudicator synthesis
      |
      v
Human Decision UI (default for canonical changes)
      |
      +--> Approve --> downstream certificate/promotion policy
      +--> Quarantine --> more evidence / rework
      `--> Reject --> preserve as negative result / superseded branch
```

The adjudicator is a replaceable model alias. It is not part of the trusted kernel and cannot override a failed hard gate. The trusted objects are the evidence, policy, append-only deliberation records, and human authority event.
