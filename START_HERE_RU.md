# SVE × TFW Synergy v1.2: начало работы

Система связывает оригинал → неизменяемые cited fragments → одобренный план → candidate → evidence → отдельную проверку → решение человека. Начните с малой локальной задачи и не считайте наличие fleet inventory доказательством работающего распределённого муравейника.

## Прочитать

- [Архитектура](docs/ARCHITECTURE.md) — что уже работает и что остаётся целевым дизайном.
- [Руководство оператора](docs/OPERATOR_RU.md) — установка, deployment, calibration и recovery.
- [Протокол](docs/PROTOCOL.md) — lifecycle, verification checklist, память и Socratic two-pass.
- [Справочник](docs/REFERENCE.md) — роли, config, команды и ограничения.

Release-specific история, migration, licensing review и validation scope сохранены в [docs/dao/v1_2](docs/dao/v1_2/INDEX.md).

## Проверить checkout

```bash
git status --short
python3 scripts/check_release.py
./colony.sh runtime-install
./colony.sh test
.venv/bin/python -m pyflakes sve_runtime scripts tools tests
.venv/bin/python scripts/synergy_v12_demo.py --output demo-v12-output
./colony.sh init
./colony.sh validate
./colony.sh doctor
```

Перед `init` выберите полный preset и проверьте его. Для первого прохода используйте local inbox; S3/MEGA и cloud providers включайте только после заполнения и проверки собственных credentials. Оплаченная подписка ChatGPT/Claude не является API key.

## Запустить локально

```bash
./colony.sh up
./colony.sh doctor --live
./colony.sh food sync
./colony.sh food list
./colony.sh food status
./colony.sh paperclip-provision --dry-run
```

`doctor --live` проверяет только доступные ему configured endpoints. Remote hosts, object storage, native subscriptions и effect receivers требуют собственных live checks.

## Первая задача

Сначала запустите готовую bounded Hive calibration:

```bash
./colony.sh hive create examples/hive/first_calibration.yaml
./colony.sh hive list
./colony.sh hive status MISSION_ID
./colony.sh hive step MISSION_ID
```

После выполнения поставленных tasks повторяйте `status` и `step` до `candidate_ready` либо `blocked`. Hive поставит все packets стадии до первого wait, проверит per-ant JSON protocol, запечатает first pass, создаст взаимные Socratic tails и потребует final verifier. Один локальный worker исполняет очередь последовательно; это не проверка distributed fleet. `candidate_ready` не выполняет review, acceptance или promotion.

Затем возьмите обратимую documentation-only цель с одним acceptance criterion. Добавьте небольшой synthetic/external material, используйте его `material_sha256` в `payload.food_refs`, создайте TFW draft и прочитайте originals до одобрения.

```bash
./colony.sh tfw create task.yaml
./colony.sh tfw status TRACE_ID
./colony.sh tfw approve-plan TRACE_ID
```

После candidate выполните короткий verification checklist, приложите реальные evidence, передайте exact artifact отдельному reviewer и только затем примите или отклоните:

```bash
./colony.sh tfw evidence TRACE_ID evidence.yaml
./colony.sh tfw review TRACE_ID review.yaml
./colony.sh tfw accept TRACE_ID 'Accept the exact reviewed candidate'
./colony.sh tfw export TRACE_ID trace-export
```

Успешный ответ модели не равен проверенному результату. Не выполненная команда должна быть указана как предложение, failure сохраняется как evidence, а interrupted task не запускается повторно до осмотра trace/artifacts/budget.

Лицензия framework-кода: SVE License v7.0 (LicenseRef-SVE-7.0), [подписанный текст](https://archive.org/details/sve-meta-license-v-7-0). Подписана и опубликована 2 января 2027 года, действует и для прежних работ; Автор может адаптировать текст до 22 марта 2027 года, 22:22 CET. TFW starter и third-party dependencies сохраняют исходные notices и права; см. [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) и [PROVENANCE.json](PROVENANCE.json).
