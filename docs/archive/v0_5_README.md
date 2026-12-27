# SVE Colony Seed v0.5.0 — Final Candidate

A small, self-hostable **stigmergic research-to-software foundry**. It turns heterogeneous Food — PDFs, AI dialogues, code/packages, notes, roadmaps, experiments, contradictions and negative results — into source-linked knowledge, work packets, candidate code, executable/statistical evidence, independent model review and human-authorized Body modules.

This release absorbs the unfinished v0.4 usability work and adds an explicit **Janitor/Optimizer ant** so the Colony does not grow into its own bureaucracy.

## Constitutional rule

> **Agents may read, debate, build and simplify. Evidence may certify. Human/policy grants canonical authority. Originals and negative results are never replaced by summaries.**

## What is new in v0.5

- one entry point: `./colony.sh`;
- `init`, `doctor`, `up`, `full-up`, `food`, `digest`, `cycle`, `goal`, `deploy`, `janitor-*`, backup and self-feed commands;
- Janitor/Optimizer role with a separate maintenance contract and non-regression gate;
- code/documentation **body-mass snapshot**: code lines, doc lines, dependencies, duplicate-line ratio, oversized files and TODO/FIXME/HACK counts;
- human-friendly Goal YAMLs instead of giant prompts;
- multi-server Ansible example where one host may carry multiple roles/profiles;
- generic many-LLM gateway configuration: local models + direct APIs + OpenRouter-style aliases can coexist;
- artifact download endpoint (`GET /v1/artifacts/{sha}`) so remote workers can retrieve immutable artifacts over the private network;
- completed v0.3 Food Intelligence files: Qdrant + local embeddings + original-grounded Reader/Critic/Historian/Synthesizer + hierarchical reduction;
- safe default remains `FOOD_AUTO_CREATE_TASKS=0` until retrieval/digestion quality is calibrated.

## Five-minute local start

```bash
unzip SVE_Colony_Seed_v0_5_0.zip
cd SVE_Colony_Seed_v0_5_0
./colony.sh init
./colony.sh tools-install   # local CLI/S3/Food Python tools
# edit .env and config/models.yaml
./colony.sh doctor
./colony.sh up
./colony.sh models-pull
```

UI:

```text
http://127.0.0.1:8080/ui/
```

Start with **small Food**: this repository, current Phase-SVD, one old Phase-SVD package, 20–50 important PDFs/notes and known negative results.

```bash
./colony.sh food ~/SVE_FOOD phase-svd
./colony.sh digest "Which Phase-SVD ideas were later contradicted or falsified?"
./colony.sh goal examples/goals/phase_svd.yaml
```

## Janitor / Optimizer

The Janitor's only job is to make the Body smaller and clearer **without silently changing meaning**:

```bash
./colony.sh janitor-scan /srv/sve-projects/phase-svd
./colony.sh janitor-submit /srv/sve-projects/phase-svd
```

It may propose dead-code removal, dependency removal, DRY cleanup, doc deduplication and smaller interfaces. It may **not** weaken tests, delete provenance/negative results, or self-certify. Lower LOC never compensates for worse correctness or performance.

See `docs/JANITOR.md`.

## Server model

A physical server may host several profiles. Suggested topology:

```text
Linux workstation: authoring, keys, Human approvals
        |
   private VPN
        |
core-a          compute-big-*         llm-big-*        observer/off-provider
core+Qdrant     workers/code-agent    Ollama+LiteLLM   warden/historian/backup
Food Intel      Janitor               consortium
```

Use `ansible/inventory.example.yml` as a template, then:

```bash
./colony.sh deploy
```

## LLM model pool

`config/models.yaml` contains logical roles, not permanent brands. Put your local model, OpenRouter routes, direct provider APIs and expensive specialist models behind one OpenAI-compatible gateway. Record `provider_family` by **base model family**, not reseller endpoint, so four aliases to the same underlying model do not become four independent reviewers.

Cheap/local models: bulk Food digestion, extraction, first-pass cleanup.

Strong code/math models: hard Rust, numerical mathematics, architecture.

Independent families: adversarial review.

Adjudicator: synthesizes disagreements but cannot override hard executable/statistical failures.

Human: canonical authority for kernel/security/critical changes and, initially, all promotions.

## Memory plane

```text
Originals (immutable bytes / S3 Food Lake)
  -> exact source locators + SHA-256
  -> PostgreSQL lexical index + Qdrant embeddings
  -> local self-debate
  -> unverified claims / contradictions / residuals
  -> tasks
  -> candidate artifacts
  -> executable + statistical gates
  -> cross-family consortium when warranted
  -> Human/policy
  -> Body
```

Vector similarity is navigation, not truth. Summaries are caches, not source replacement.

## Recommended first curriculum

1. Colony eats itself, but cannot self-promote.
2. Phase-SVD: objective mathematical oracles + performance metrics.
3. 5000+ page corpus: map ideas/contradictions/negative results before code generation.
4. Graph bottleneck engine: distributed workers, sharding and requeue on worker death.
5. Harmonic Intelligence only after the previous loops are stable.

## Validation status

This package is structurally validated in the build environment with Python compilation, YAML/TOML parsing, shell syntax checks, manifest/checksum generation and archive verification. Rust compilation, Docker execution, PostgreSQL migrations and external LLM/Qdrant/Ollama connectivity require your Linux/Contabo environment and therefore remain first-deployment gates.

Start with `START_HERE_RU.md`.
