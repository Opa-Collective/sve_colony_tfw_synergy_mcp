# SVE Colony v0.9 — запуск

В составе: Paperclip, отдельные Hermes builder/researcher, общий шлюз API,
Rust/PostgreSQL, роли и бюджеты; Food Intelligence включается отдельными профилями.
Стартовая конфигурация работает с локальным Ollama/Qwen. Облачные API включаются явно.

## 1. Сервер Contabo

Нужны Linux, Git, Python 3.11+, Docker Engine и **Docker Compose 2.30+**.
Docker уже может быть установлен в вашем Contabo application image; проверьте
`docker info` и `docker compose version`. Для установки используйте
[официальную инструкцию Docker](https://docs.docker.com/engine/install/).

Полный запуск с локальным Qwen 8B требует заметно больше памяти/диска, чем API-only
конфигурация. Начните с одного сервера; размер VPS подбирайте по реальным замерам.
Первичная сборка Paperclip/Hermes загружает исходники и зависимости и может занять время.

```bash
unzip SVE_Colony_Seed_v0_9_0.zip
cd SVE_Colony_Seed_v0_9_0
chmod +x colony.sh
./colony.sh init
```

`init` создаёт разные случайные ключи. Основные настройки находятся в
`config/colony.yaml`, ключи — в `.env`. Команды не выполняют `.env` как shell-код.
Не редактируйте автоматически создаваемые `runtime/*` вручную.

```bash
./colony.sh up
./colony.sh models-pull
./colony.sh doctor --live
```

`up` скачивает закреплённые исходники Paperclip/Hermes, проверяет commit SHA и строит
контейнеры. Следующий `up` применяет изменения YAML; состояние остаётся в томах/каталогах.
`models-pull` запускайте после старта Ollama и дождитесь завершения загрузки моделей.

## 2. Доступ с Mac / Linux

По умолчанию сервисы публикуются только на loopback сервера. На своём компьютере:

```bash
ssh -N -L 3100:127.0.0.1:3100 -L 8080:127.0.0.1:8080 -L 8090:127.0.0.1:8090 USER@VPS
```

- Paperclip: `http://localhost:3100`.
- SVE decisions: `http://localhost:8080/ui/`.
- Операционный API: `http://localhost:8090` с соответствующим ключом.

В SVE UI используйте **COLONY_HUMAN_TOKEN**, имя оператора и «Save session».
Этот ключ хранится в текущей сессии браузера; агенты его не получают.

## 3. Подключить Paperclip

Войдите/создайте аккаунт владельца в Paperclip. Получите board token через
официальный CLI с подключённым API-base; Node >=24 нужен только для этого CLI
(серверный Node входит в Docker image):

```bash
npx paperclipai auth login --api-base http://localhost:3100 --no-browser
npx paperclipai token board create --api-base http://localhost:3100 --name sve-setup --ttl-days 7
```

Откройте URL подтверждения, показанный CLI. Перенесите одноразово показанный
`token` в `.env` на сервере: `PAPERCLIP_BOARD_TOKEN=...`.

На сервере:

```bash
./colony.sh paperclip-provision --dry-run
./colony.sh paperclip-provision
```

Создаётся/reuses компания SVE Colony и агенты `SVE-architect`, `SVE-scout`,
`SVE-builder`, `SVE-verifier`, `SVE-historian`, `SVE-janitor`, `SVE-warden`.
Их callback keys сохраняются отдельно; board token в контейнеры агентов не передаётся.
Повторный provisioning обновляет управляемых агентов и переиспользует их ключи.

Создайте Paperclip issue со статусом `todo`, назначьте соответствующему агенту.
После assignment/manual wake появятся предложение, SHA-256 артефакта и `in_review`.
Ошибка/нехватка доказательств приводит к `blocked`/quarantine.
Периодический heartbeat по умолчанию выключен (`heartbeat_seconds: 0`).

## 4. DeepSeek / Claude / OpenAI / OpenRouter

В `config/colony.yaml` включите нужные `providers.*.enabled`; в `.env` заполните
соответствующие API keys. OpenAI здесь подключается через **OpenAI API**.
Модели и предпочтения меняются в `models` / `roles`; есть маршруты по сложности.

Материал по умолчанию имеет класс `private`: inference идёт только в модели
с `data_class: private`. Для подходящей к облачным API задачи укажите
`data_class: external` в Goal YAML либо label `sve:external` в Paperclip.
Связанный private SVE source нельзя переименовать в external одним label.

```bash
./colony.sh render
./colony.sh up
./colony.sh operations
```

Числа `input_usd_per_million` / `output_usd_per_million` — консервативные
коэффициенты оператора. Они **не являются актуальными тарифами**.
Замените их после проверки стоимости выбранных моделей. SQLite-журнал сохраняет
суточные, месячные, task/call limits и расходы после перезапуска.
Локальные вызовы имеют нулевой inference-тариф, но ограничены числом вызовов/параллелизмом.

## 5. Результаты, проверки, принятие

Hermes пишет кандидаты в свой workspace. Канонические проекты доступны read-only
через `projects/` → `/projects`; Docker socket и домашние ключи компьютера не монтируются.
В managed Hermes контейнерах найденные candidate files загружаются как SVE artifacts.

Для независимого verifier issue добавьте отдельной строкой в описание:

```text
SVE_SOURCE_TASK_ID: UUID-ГОТОВОЙ-BUILDER-ЗАДАЧИ
```

Bridge прочитает сохранённую candidate-family/provenance. Если независимой
разрешённой модели нет, результат отправится в quarantine, без фиктивной проверки.
Local-only panel из одной family не достигает кворума из трёх.

Выполните реальные проектные тесты и независимое воспроизведение, сохраните логи.
Заполните копию `examples/evidence.example.yaml`: true ставится только по реально
полученным доказательствам, пути `files` отсчитываются от этого YAML.

```bash
./colony.sh evidence-submit TASK_UUID /path/evidence.yaml
./colony.sh resolve TASK_UUID approve "Verified checks and independent reproduction"
```

Можно использовать UI для approve/quarantine/reject. Backend отклонит approve
с worker token либо отсутствующими/проваленными required gates.
Принятие записывает решение; применение patch/merge/deploy остаётся отдельным действием оператора.

## 6. Food, Janitor, backup

Для Food добавьте `knowledge` и `intelligence` в profiles и `food.enabled: true`.
Сначала `models-pull`, затем `up`, затем:

```bash
./colony.sh tools-install
./colony.sh food /path/SVE_FOOD research
./colony.sh digest "Какие идеи опровергнуты отрицательными результатами?"
./colony.sh janitor-scan ./projects/my-project
./colony.sh backup
./colony.sh restore-test backups/CREATED_BACKUP_DIRECTORY
```

Backup временно останавливает активные сервисы кроме PostgreSQL, сохраняет core DB,
artifacts, Paperclip/Hermes/integration state и конфиги, затем запускает сервисы.
Он содержит ключи; храните его с ограниченным доступом и скопируйте вне основного VPS.
Restore-test проверяет SVE DB и целостность архивов. Полное восстановление Paperclip/Hermes
проверяйте отдельным staged boot, сохраняя их data directories целиком.

## 7. Проверка релиза

```bash
./colony.sh validate
./colony.sh test
cargo test --workspace --locked
```

Смотрите `docs/TEST_REPORT_v0_9.md`: тестовые HTTP fixtures отделены от настоящего
запуска Docker/моделей на VPS. После вашего запуска доступны `doctor --live` и
`scripts/live_smoke.py` для проверки реального пути с локальной моделью.

Расширение на другие Contabo/Linux узлы, нативный Ollama на Mac и подключение
уже установленного Hermes/Paperclip описаны в `docs/DEPLOYMENT_v0_9.md`.
