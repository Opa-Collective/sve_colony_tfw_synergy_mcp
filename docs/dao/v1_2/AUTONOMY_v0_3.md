# Autonomy Policy v0.3

Historical design policy. Current v0.9 task spawning is disabled; use
config/colony.yaml and docs/SECURITY.md for effective execution/authority settings.

The colony may autonomously **read, index, debate, propose and schedule**. It may not autonomously grant itself high-consequence authority.

Recommended default:
- automatic: original ingestion, extraction, embedding, local debate, candidate relations, low-risk work-packet creation;
- automatic but independently checked: routine candidate code generation and benchmarks in disposable workers;
- human-required: Body promotion, kernel changes, security/policy changes, secrets, deployment, destructive migrations, money/physical effects.

`self-debate` means one model takes adversarial roles. It can expose omissions from an earlier pass, but it is correlated and must not be counted as independent votes in the consortium.

The target is not "AI does everything". It is **human attention only where authority or irreducible judgment is needed**.


## Bootstrap recommendation
For the first calibration run keep `FOOD_AUTO_DIGEST=1` but `FOOD_AUTO_CREATE_TASKS=0`. This allows the colony to build its memory and expose bad retrieval/over-fragmentation without flooding the task queue. After inspection, turn task creation on. Autonomous candidate code is generated only for work packets that name a mounted `repo_relpath`; canonical checkout remains read-only to the builder.
