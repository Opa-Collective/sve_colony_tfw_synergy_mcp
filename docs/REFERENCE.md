# Справочник v1.2

Краткая карта команд, конфигурации, ролей и сохранённой документации. Рабочие значения всегда берутся из `config/colony.yaml`; примеры не переопределяют его.

## Канонические документы

- [ARCHITECTURE.md](ARCHITECTURE.md) — границы, реализованная система и целевой муравейник.
- [OPERATOR_RU.md](OPERATOR_RU.md) — установка, первый запуск, задачи и проверка.
- [PROTOCOL.md](PROTOCOL.md) — task/result protocol, Socratic pass, память и calibration.
- [REFERENCE.md](REFERENCE.md) — этот справочник.

Исторические и release-specific документы сохранены в [dao/v1_2](dao/v1_2/INDEX.md). Более ранние снимки остаются в [archive](archive/), машинные validation artifacts — в [validation](validation/README.md).

## Источники истины

| Область | Файл или каталог |
|---|---|
| Effective runtime | `config/colony.yaml` |
| Human ant map | `config/ants.yaml` |
| Hive orchestration | `sve_runtime/hive.py` |
| Authority roles | `config/agents.yaml` |
| Shared labor rules | `sve_runtime/labor_rules.md` |
| CLI | `colony.sh`, `sve_runtime/cli.py` |
| Generated deployment | `docker-compose.yml`, `runtime/` |
| Database schema | `db/migrations/` |
| Fleet | separate operations repository `../devops` (not included) |
| Provenance and dependencies | `PROVENANCE.json`, `RUNTIME_DEPENDENCIES.json`, `THIRD_PARTY_NOTICES.md` |
| Release integrity | `SHA256SUMS`, `MANIFEST.md` |

`runtime/` и root `docker-compose.yml` генерируются. Изменения делаются в source/config и `sve_runtime/render.py`, затем выполняется `./colony.sh render`.

## Effective roles

`config/colony.yaml` определяет девять исполняемых ролей:

| Role | Runtime | Назначение |
|---|---|---|
| `wasm-executor` | Core-Wasm | чистое bounded execution |
| `digestor` | LLM | краткое cited digestion |
| `scout` | Hermes researcher | поиск и разведка в разрешённом контексте |
| `architect` | LLM | план и декомпозиция |
| `builder` | Hermes builder | candidate files и implementation proposal |
| `verifier` | LLM | независимая проверка |
| `historian` | LLM | chronology, provenance и negative results |
| `janitor` | LLM | предложения по упрощению |
| `warden` | LLM | security/policy review |

`consortium` является coordinator role в worker queue, но не отдельной записью в `roles`. Paperclip настраивает семь API role accounts и семь subscription twins. Это текущее количество учётных записей, а не фиксированное число AntClass или AntRun.

Hive загружает восемь `ant_classes` из `config/ants.yaml`: `digestor`, `scout`, `architect`, `builder`, `verifier`, `historian`, `janitor`, `warden`. Каждая запись сейчас содержит ровно `role`, `runtime`, `capabilities`, `max_parallel`. Houses, `user_ants`, `ide_ants` и model maps в этом файле остаются human map; Hive не использует их для placement.

## Конфигурация

Основные sections `config/colony.yaml`:

- `deployment`: profiles, bind addresses, ports, state/projects paths, image pins и nodes;
- `colony`: queue endpoint, lease, worker roles и hard gates;
- `paperclip`: private board adapter, managed roles и callback;
- `hermes`: managed instances, toolsets, offline/network boundary;
- `gateway`, `providers`, `models`, `roles`: routing, privacy, prices и concurrency;
- `review`, `budgets`, `autonomy`: independent families, ceilings и authority;
- `tfw`, `materials`, `wasm`, `sle`, `effects`: trace, execution и promotion;
- `digestion`: food sources, chunks, MCP, quotas, sync и backup.

Secrets хранятся в `.env`. Они не помещаются в YAML, docs, task payload или agent context.

## Команды

```bash
./colony.sh runtime-install
./colony.sh test
./colony.sh init
./colony.sh validate
./colony.sh doctor
./colony.sh up
./colony.sh status
./colony.sh logs
```

Материалы и food:

```bash
./colony.sh material add FILE --kind dialogue|pdf|software|text|binary|wasm
./colony.sh material hybrid NAME HASH...
./colony.sh food sync
./colony.sh food list
./colony.sh food status
./colony.sh food digest HASH
./colony.sh food backup
```

TFW и SLE:

```bash
./colony.sh tfw create TASK.yaml
./colony.sh tfw approve-plan TRACE_ID
./colony.sh tfw status TRACE_ID
./colony.sh tfw evidence TRACE_ID EVIDENCE.yaml
./colony.sh tfw review TRACE_ID REVIEW.yaml
./colony.sh tfw accept TRACE_ID RATIONALE
./colony.sh tfw export TRACE_ID DIRECTORY
./colony.sh sle head PROJECT
./colony.sh sle candidate HASH
./colony.sh sle replay HASH
./colony.sh sle effects
./colony.sh sle audit
```

Hive:

```bash
./colony.sh hive create examples/hive/first_calibration.yaml
./colony.sh hive list
./colony.sh hive status MISSION_ID
./colony.sh hive step MISSION_ID
```

Еда: `hive create FILE FOOD_SHA...` добавляет material hashes в `food_refs`. Wasm-муравей: `wasm: {module_sha256, input, house?, gather?}` — `house` закрепляет дом флота (роль `anthill@<house>`), `gather: <id ранней стадии>` передаёт её Wasm-выходы как `input.gathered`. Миссия словаря из локальных файлов: `.venv/bin/python scripts/lexicon_mission.py --name N --set SET --module examples/wasm/lexicon.wasm --houses son1,son2,pair,mother --text F... --audio W... --image P... --video Y... --out M.yaml`. Задача подписочному агенту Paperclip: `./colony.sh issue SVE-builder-codex-user 'TITLE' FILE`.

`create` только валидирует и сохраняет mission. Каждый `step` выполняет один переход: submit stage, seal готовые tasks, submit Socratic tails либо advance. После выполнения worker tasks повторяйте `status`/`step`. Terminal mission status: `candidate_ready` или `blocked`; review, acceptance и promotion выполняются отдельно.

Maintenance:

```bash
./colony.sh janitor-scan PATH
./colony.sh janitor-submit PATH
./colony.sh self-feed
./colony.sh backup
./colony.sh restore-test BACKUP_DIRECTORY
```

## Сервисы и trust boundaries

| Service | Назначение | Authority |
|---|---|---|
| Colony API | task queue, artifacts, events, decisions | central application state |
| Integration | gateway, TFW/SLE cell, worker, Paperclip bridge | single active local P0 writer |
| LiteLLM | provider proxy | inference only |
| Hermes instances | bounded candidate workspace | no canonical mutation or deployment |
| Paperclip | human workflow and role accounts | advisory queue/UI |
| Food MCP | scoped immutable reads and originals viewer | read-only for agents |
| PostgreSQL | shared task/application records | database writer through API |
| Materials/CAS | content-addressed originals and outputs | immutable content identity |

Published ports and URLs зависят от effective config. Default/host presets привязывают сервисы к loopback либо private network; перед внешним bind требуется явная конфигурация.

## Проверка

Локальный minimum:

```bash
./colony.sh test
.venv/bin/python -m pyflakes sve_runtime scripts tools tests
./colony.sh validate
./colony.sh doctor
```

`doctor` без `--live` проверяет конфигурацию и локальные prerequisites. `doctor --live` и `scripts/live_acceptance_v12.py` требуют реально запущенных сервисов и credentials. Исторический объём выполненной проверки сохранён в [TEST_REPORT_v1_2.md](dao/v1_2/TEST_REPORT_v1_2.md) и [validation](validation/README.md); он не доказывает состояние текущего fleet.

После source edits release checks дополнительно требуют:

```bash
./colony.sh render
./colony.sh test
.venv/bin/python -m pyflakes sve_runtime scripts tools tests
python3 scripts/build_release_v12.py /tmp/sve-release.zip
python3 scripts/check_release.py
```

## Известные границы

- Один active integration process владеет P0 cell; active-active authority и automatic failover не реализованы.
- Fleet inventory не означает, что все узлы исполняют AntRun. Текущий deployment необходимо проверять на фактических hosts.
- `allow_task_spawn` отключён. Hive исполняет bounded ordered stages, stage fan-out, barriers и Socratic tails; произвольный DAG, automatic decomposition, quorum/merge и fleet placement не реализованы.
- Hive ищет attempts по точному `attempt_key` + `data_class`; semantic/fuzzy index, concept equivalence и invalidation relations не реализованы.
- Stage packets ставятся в очередь до первого wait, но один локальный integration worker исполняет их последовательно. Distributed worker pool не подтверждён.
- `schedule` сохраняет `next_due` только после `candidate_ready`; recurring daemon и auto-promotion отсутствуют.
- Image-only PDF требует отдельного OCR workflow.
- Receiver отвечает за idempotency внешнего effect; uncertain delivery не повторяется автоматически.
- Model prices — operator budgeting coefficients, а не provider invoices.
