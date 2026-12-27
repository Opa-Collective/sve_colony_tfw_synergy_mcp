# SVE Colony Seed v0.5.0 — быстрый запуск

## 0. Идея в одной строке

**Еда -> оригиналы -> поиск -> локальные LLM-муравьи спорят -> work packets -> код/эксперимент -> hard gates -> независимые reviewers -> Человек -> Body.**

Janitor после этого пытается убрать лишнее, но не имеет права ухудшить поведение или доказательства.

## 1. Разверните локально

```bash
unzip SVE_Colony_Seed_v0_5_0.zip
cd SVE_Colony_Seed_v0_5_0
./colony.sh init
```

Для локальных CLI/Food/S3 tools один раз:

```bash
./colony.sh tools-install
```

Отредактируйте `.env`:

- `COLONY_API_TOKEN`, `POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`;
- IDs/API keys тех LLM API, которые хотите использовать;
- `LOCAL_CHAT_MODEL`, `LOCAL_EMBED_MODEL`;
- при необходимости S3/MEGA S4 параметры.

Отредактируйте:

```text
config/models.yaml       кто дешёвый/сильный/математик/reviewer
config/litellm.yaml      реальные API/model IDs
config/projects.yaml     ваши Git repositories
config/gates.yaml        statistical acceptance
config/maintenance.yaml  ограничения Janitor
```

Проверьте:

```bash
./colony.sh doctor
```

Поднимите минимальное ядро:

```bash
./colony.sh up
./colony.sh models-pull
```

UI: `http://127.0.0.1:8080/ui/`.

## 2. Если локальная LLM живёт на отдельном мощном Contabo

На LLM-сервере укажите profiles `[local-llm,llm,consortium]`, на core — `[core,knowledge,intelligence]`. Между ними используйте **private VPN IP**, не публичный Ollama/Qdrant/Postgres порт.

`ansible/inventory.example.yml` уже показывает эту схему. Один сервер может иметь несколько profiles.

После заполнения inventory/Vault:

```bash
./colony.sh deploy
```

## 3. Куда класть Food

Локально удобно:

```text
~/SVE_FOOD/
  papers/
  ai-dialogues/
  ideas/
  roadmaps/
  old-code/
  packages/
  experiments/
  negative-results/
  random/
```

Food может противоречить сам себе. Это нормально: старые идеи не переписываются, а связываются `contradicts/refines/supersedes/falsifies/...`.

Ингест:

```bash
./colony.sh food ~/SVE_FOOD research
```

Для огромного архива храните originals в MEGA S4/S3-compatible Food Lake, а активную выборку регистрируйте в Colony через `tools/s3_food_sync.py`.

## 4. Первые две недели — без лавины задач

Оставьте:

```text
FOOD_AUTO_DIGEST=1
FOOD_AUTO_CREATE_TASKS=0
```

Проверьте 100–300 реальных поисковых вопросов по вашему корпусу. Нужны случаи:

- русский/английский;
- формулы и имена алгоритмов;
- code symbols;
- одинаковые идеи разными словами;
- ранняя идея и позднее отрицание;
- hard negatives.

Только когда retrieval/digestion адекватны, включите автоматическое создание ограниченного числа задач.

## 5. Как ставить цель

Не пишите giant prompt. Создайте YAML Goal. Примеры в `examples/goals/`.

```bash
./colony.sh goal examples/goals/phase_svd.yaml
```

Минимум:

```yaml
name: my-goal
project: phase-svd
repo_relpath: phase-svd
objective: "ускорить алгоритм без ухудшения точности"
constraints:
  - no hidden benchmark special cases
acceptance:
  - reconstruction must not regress
  - wall time statistically non-inferior
risk: high
budget: {planning_usd: 5, total_usd: 30}
```

## 6. LLM-роли

Практический default:

```text
local-fast        PDF/notes digestion, tags, duplicates, cheap Janitor
cheap-cloud       scout, routine code/docs
strong-code       Rust/architecture/hard refactor
strong-math       SVD/proofs/numerical checks
reviewer A/B/C/D  разные base-model families
adjudicator       сильная модель, синтез disagreement
Human             финальная authority
```

Если одна и та же модель доступна напрямую и через OpenRouter — это **одна family**, не два независимых эксперта.

## 7. Janitor / Optimizer

```bash
./colony.sh janitor-scan /srv/sve-projects/phase-svd
./colony.sh janitor-submit /srv/sve-projects/phase-svd
```

Janitor получает низкий priority: он убирает мусор после рабочих изменений и периодически обслуживает Body. Его кандидаты обязаны пройти functional/math/stat gates как обычный код.

## 8. Четыре первых примера

### A — Colony сама себя

```bash
./colony.sh self-feed
./colony.sh goal examples/goals/colony_self_improve.yaml
```

Она может написать candidate patch собственного kernel, но promotion всегда Human-required.

### B — Phase-SVD

Дайте current repo + старую версию + статьи + notes + negative results. Запустите `phase_svd.yaml`. Это лучший первый end-to-end проект из-за численных oracles.

### C — 5000+ страниц

Запустите `corpus_map.yaml`. Первый pass **не пишет продукт**: только source-linked map, contradictions, supersessions, residuals и implementation dependencies.

### D — Graph bottleneck

Запустите `graph_bottleneck.yaml`. Цель первого этапа — sharding/locality/worker-death benchmark, а не сразу "Google scale" claim.

## 9. Что значит "непотопляемо"

Не бессмертный сервер. А скучная смерть любого worker:

```text
worker dies -> lease expires -> job requeues -> original/artifact/evidence remain
```

Canonical truth не должна жить только на compute worker. Для реальной HA добавьте второй provider/witness/offsite backup после того, как один core стабильно работает и restore drill действительно проходит.

## 10. Перед настоящим запуском

```bash
./colony.sh validate
cargo fmt --check
cargo clippy --workspace --all-targets
cargo test --workspace
./colony.sh up
./scripts/smoke.sh
./colony.sh backup
./colony.sh restore-test
```

Возможно с Богом — но каждый automation claim всё равно должен оставить проверяемый след.
