# Agent protocol

Every agent returns a structured envelope:

```json
{
  "task_id": "...",
  "role": "builder",
  "conclusion": "...",
  "artifacts": ["sha256:..."],
  "evidence": ["run:..."],
  "uncertainty": ["..."],
  "counterexamples": ["..."],
  "residual_questions": ["..."],
  "requested_next_tasks": []
}
```

The system should prefer a small work packet over a giant context window. Strong models receive only the dependency slice needed for the task.

## Model economics

Suggested policy:

- local/cheap: parse, tag, deduplicate, extract source spans, simple tests;
- medium: code changes, documentation, routine architecture;
- expensive: hard mathematics, nontrivial Rust, adversarial verification;
- independent expensive provider: high-risk verifier;
- human: unresolved trade-off, novelty judgment, ethical/high-consequence authority.
