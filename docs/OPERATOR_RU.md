# Руководство оператора

Практический путь от чистого checkout до первой проверяемой задачи. Архитектурные обещания и ограничения описаны в [ARCHITECTURE.md](ARCHITECTURE.md), schemas — в [PROTOCOL.md](PROTOCOL.md), команды и конфигурация — в [REFERENCE.md](REFERENCE.md).

## Требования

- Linux/WSL, Python 3.11+ и Docker Compose v2;
- ключи только для явно включённых providers;
- локальный диск для active P0 cell;
- sibling repository `../devops` только для операций с настроенным fleet.

Подписка ChatGPT/Claude не является API credential. Не включайте provider без собственного действующего доступа.

## Чистая локальная проверка

```bash
git status --short
python3 scripts/check_release.py
./colony.sh runtime-install
./colony.sh test
.venv/bin/python -m pyflakes sve_runtime scripts tools tests
./colony.sh validate
./colony.sh doctor
```

`doctor` без `--live` не подтверждает Docker services, сеть, provider API, Paperclip, Hermes, MEGA S4 или remote fleet. Проверяйте каждый live boundary отдельно после запуска.

Для executable local demonstration:

```bash
.venv/bin/python scripts/synergy_v12_demo.py --output demo-v12-output
```

Demo использует fixtures там, где это указано в report; он не подтверждает production deployment.

## Конфигурация и секреты

Выберите один полный preset и скопируйте его в `config/colony.yaml`. Перед init проверьте profiles, bind addresses, data classes, providers, model aliases, budgets, source limits и paths.

```bash
./colony.sh init
./colony.sh render
./colony.sh validate
```

Секреты:

| Где                         | Что                                                               |
| ------------------------------ | -------------------------------------------------------------------- |
| `.env`                       | локальная рабочая копия, mode 0600, не в Git |
| `/opt/sve-colony/.env`       | runtime copy на primary host                                       |

Не помещайте secrets в YAML, issue description, food, trace evidence или agent workspace.

## Локальный запуск

```bash
./colony.sh up
./colony.sh status
./colony.sh doctor --live
```

Для включённых local models:

```bash
./colony.sh models-pull
```

Paperclip сначала проверьте без записи:

```bash
./colony.sh paperclip-provision --dry-run
./colony.sh paperclip-provision
```

`paperclip-provision` создаёт role accounts и настроенные subscription twins. Они являются интерфейсами ролей, а не гарантированно работающими параллельными AntRun. Проверьте фактические login, quota и heartbeat в live окружении.

## Fleet deployment

Из `../devops`:

```bash
./fleet graph
./fleet ping
./fleet docker --limit colony_primary
./fleet colony --limit colony_primary
```

Затем на primary:

```bash
./fleet cli doctor --live
./fleet cli food status
```

Текущий Ansible colony play разворачивает primary. Наличие `colony_replica`, `workers` и других групп в inventory само по себе не означает, что на них запущены colony workers или replica. Не заявляйте готовность fleet до проверки inventory, play recap, container health, network paths и live acceptance на каждом intended host.

Для configured Contabo staging после запуска:

```bash
SVE_CONFIG=config/colony.contabo.example.yaml .venv/bin/python scripts/live_acceptance_v12.py
```

Скрипт прикладывает фактические evidence там, где может выполнить проверки. Live policy задачи всегда берётся работающим integration service из authoritative production config: если там научные gates, четыре технических PASS не разрешают acceptance. Review и acceptance остаются отдельными действиями оператора.

## Food и оригиналы

Начните с local inbox. S3-compatible source включайте после проверки endpoint, region, bucket, prefix, credentials, data class, capacity и recovery.

```bash
./colony.sh food sync
./colony.sh food list
./colony.sh food status
./colony.sh food digest MATERIAL_SHA256
```

Задача получает material envelope hashes через `payload.food_refs`. Runtime замораживает точные digestion versions в plan; последующее изменение source не меняет approved snapshot.

По default local preset:

- MCP: `http://127.0.0.1:8091/mcp`;
- human originals viewer: `http://127.0.0.1:8091/food`.

Remote URL зависит от private network и effective config. Agent получает bounded read grant, но не source credentials, arbitrary path или право расширить snapshot.

## Первая калибровочная задача

Сначала проверьте bounded Hive на готовой read-only mission:

```bash
./colony.sh hive create examples/hive/first_calibration.yaml
./colony.sh hive list
./colony.sh hive status MISSION_ID
./colony.sh hive step MISSION_ID
```

`step` создаёт и одобряет task-scoped TFW plans через `COLONY_HUMAN_TOKEN`; проверьте mission objective, constraints и budget до этой команды. Все packets стадии ставятся в очередь до первого ожидания, но один локальный integration worker исполняет их последовательно. После завершения поставленных tasks повторяйте `status` и `step` до `candidate_ready` либо `blocked`.

Проверьте exact result artifact и обязательные `conclusion`, `verification_steps`, `checks_run`, `unchecked`, `uncertainty`, `counterexamples`, `blind_spots_request`. На fan-out стадии у каждого member должен появиться отдельный tail с `missed`, `contradictions`, `additional_checks`. Final verifier должен получить sealed upstream results. `candidate_ready` не означает review, acceptance или promotion.

Затем возьмите малую documentation-only цель: исправить одну конкретную несогласованность или ссылку. Не используйте deployment, secrets, destructive migration или kernel self-modification.

1. Добавьте synthetic/external text material и сохраните `material_sha256`.
2. Создайте task YAML с одной целью, точными acceptance criteria, verification plan, stop conditions, `data_class`, budget и `food_refs`.
3. Создайте draft и прочитайте frozen plan и оригиналы.
4. Одобрите plan только после проверки scope.
5. Дождитесь candidate, сохраните artifact hash и выполните предложенный checklist.
6. Прикрепите реальные evidence, включая failures.
7. Передайте точный candidate отдельному reviewer.
8. Примите либо отклоните результат и экспортируйте trace.

```bash
./colony.sh tfw create task.yaml
./colony.sh tfw status TRACE_ID
./colony.sh tfw approve-plan TRACE_ID
./colony.sh tfw evidence TRACE_ID evidence.yaml
./colony.sh tfw review TRACE_ID review.yaml
./colony.sh tfw accept TRACE_ID 'Accept the exact reviewed candidate'
./colony.sh tfw export TRACE_ID trace-export
```

Hive status должен содержать отдельные member/tail tasks, exact artifacts и claims. Это подтверждает bounded WorkGraph и Socratic exchange, но не одновременное исполнение или fleet placement. Точный протокол описан в [PROTOCOL.md](PROTOCOL.md).

**Лестница стоимости.** Подписки (подписочные агенты Paperclip) → бесплатные (free-gemini, free-gemini-lite) → платные API (DeepSeek, OpenRouter, OpenAI, платный Gemini) — только когда нижние ступени заняты/упали или Отец явно назначил модель муравью (`models:` — тяжёлая математика, длинный контекст, независимое семейство). Поле `billing` в `config/colony.yaml`.

Автопилот экспортирует завершённые вызовы всех Hive-миссий в company cost
ledger Paperclip. У задач, созданных из Paperclip, сохраняется `issueId`; у
CLI-миссий стоимость остаётся на уровне компании без фиктивной задачи.
`UNPRICED` и `BYPASS` означают неизвестную стоимость, а не подтверждённый ноль.

## Paperclip как пульт Муравейника

1. В Paperclip (:3100) создай проект и задачу: заголовок — цель, описание — что нужно, ограничения, критерии. Еда: строка `SVE_FOOD_REFS: <sha>,<sha>`; облачные модели: метка `sve:external`.
2. Назначь задачу агенту **SVE-hive**. Переводчик (каста `hive`) пишет миссию — документ задачи `hive-mission` (YAML: стадии, муравьи `SVE-<CLASS>-n`, бюджет) — и ставит карточку «Start mission» (только человек).
3. Уточнение: правь документ сам (твоя версия идёт на подтверждение как есть) или «Request changes» с причиной и `@SVE-hive` в комментарии — переводчик перепишет.
4. «Start mission» → миссия создана; автопилот хоста (cron, раз в минуту) сверяет в Paperclip: принял человек, та же ревизия, тот же текст — и только тогда запускает муравьёв.
5. Итог приходит комментарием в задачу: выводы каждого муравья, что проверить, что не проверено, предложения переформулировать задачу; статус `in_review` (или `blocked`). Принять или отклонить — твоё решение.

Интеграция не держит человеческий ключ: подтверждение исполняет только хост после собственной сверки. Последний прогон автопилота: `runtime/paperclip/hive-autopilot.last.json`.

## Проверка результата муравья

Каждый handoff должен дать короткий checklist:

1. точный объект или artifact hash;
2. команда либо ручное действие;
3. ожидаемый результат;
4. что уже выполнялось и где evidence;
5. что осталось непроверенным.

Если модель написала «tests passed» без evidence, считайте проверку невыполненной. Для Hive фактически выполненное находится в `checks_run`, инструкция — в `verification_steps`, остаток — в `unchecked`. Reviewer должен отличаться от executor и ссылаться на exact candidate/evidence.

## SLE body и эффекты

Body task задаёт `payload.body: {project, expected_head}` и возвращает ровно `state`, `outputs`, `effects`. Outputs становятся immutable artifacts. Effects по умолчанию пусты.

```bash
./colony.sh sle head PROJECT
./colony.sh sle candidate CANDIDATE_ID
./colony.sh sle replay CANDIDATE_ID
./colony.sh sle effects
./colony.sh sle dispatch EFFECT_ID
./colony.sh sle audit
```

Dispatch разрешён только для connector, включённого в config и approved plan. Interrupted или uncertain delivery не повторяется автоматически; оператор сначала сверяет состояние receiver.

## Backup и восстановление

```bash
./colony.sh food backup
./colony.sh backup
./colony.sh restore-test BACKUP_DIRECTORY
```

Успешное создание backup не равно проверенному восстановлению. Храните независимую копию, сверяйте manifest/checksums и регулярно выполняйте restore test в новом каталоге.

## Subscription и free backends

Команды `../devops/fleet login paperclip|claude|codex|copilot|status` относятся к реально установленному Paperclip окружению. `quota-route` может передавать unstarted issues API twin при известной quota, но отсутствие quota telemetry не считается исчерпанием.

Free relay относится только к external low-stakes work. Его provider list, availability и ответы нестабильны; проверяйте live endpoint перед каждой серией задач. Не передавайте туда private food или реальные credentials.

## Остановка и диагностика

```bash
./colony.sh status
./colony.sh logs
./colony.sh operations
./colony.sh doctor --live
./colony.sh down
```

При interrupted Hermes/task/effect не запускайте повтор вслепую. Сначала проверьте task, trace, artifact store, budget ledger и receiver. Новый bounded trace должен ссылаться на предыдущий отрицательный или неопределённый результат.
