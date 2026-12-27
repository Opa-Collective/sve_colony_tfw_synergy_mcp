# HermesAI primary + PaperclipAI food replica

Рекомендуемый старт: основной слой «еды» на HermesAI, проверяемая копия на PaperclipAI. Основание — указанные ранее 18 CPU/96 GB RAM/600 GB NVMe и 8 CPU/24 GB RAM/300 GB SSD. Это размеры из предоставленного списка, не результат live inventory и не подтверждение выделенных физических ядер.

| Узел | Роль |
|---|---|
| HermesAI | Единственный integration/SLE writer; originals, digestion, MCP; CPU inference; sync и snapshots |
| PaperclipAI | Read-only originals/food/MCP mirror; периодический pull; без ключей LLM, S3, signing, task API |
| Другой VPS / локальный Linux/macOS | MCP host или inference endpoint; отдельная установка клиента/модели и приватный канал |

На PaperclipAI можно оставить уже установленный Paperclip в отдельном сервисе. Replica preset управляет только food mirror. Если основной Paperclip уже работает отдельно, уберите paperclip из deployment.profiles основного preset и задайте его private internal_url/host_url/callback allowlist по инструкции v1.1; интеграция использует его API. Полный primary preset для новой установки запускает managed stack на основном узле.

## Основной узел: новая установка

```bash
python3 scripts/check_release.py
cp config/colony.hermes-primary.example.yaml config/colony.yaml
./colony.sh runtime-install
./colony.sh init
# Заполните свои source/model/network settings в YAML; ключи — в .env.
./colony.sh validate
./colony.sh up
./colony.sh food sync
./colony.sh food list
```

Docker Engine/Compose должны быть установлены; vendor pins проверяются перед сборкой Paperclip/Hermes. Новые profiles: food-mcp, food-sync, food-backup. Последние два выполняют расписание внутри своего процесса; не запускайте второй постоянный watcher на том же state. Разовый sync/backup использует process lock.

Trace/food SQLite используют DELETE journal и synchronous=EXTRA для writer, чтобы MCP читал state с read-only volume без создания WAL/SHM. Рабочие транзакции сохраняют блокировки SQLite; это профиль одного integration writer, а не распределённая база.

Integration/food контейнеры получают UID:GID пользователя, выполняющего init/render. Private usage/backup directories создаются заранее этим пользователем; Docker не должен создавать их от root. Init/up запускайте от одного владельца на каждом узле; Ansible использует colony. При переносе ранее созданного root-owned state сначала остановите старые writers и переназначьте владельца private state/usage/food-backup вашему оператору. Не открывайте private файлы всем пользователям ради запуска.

MCP: `http://127.0.0.1:8091/mcp`; человеческий viewer: `http://127.0.0.1:8091/food`. Удалённый доступ через существующий VPN или SSH port forwarding. Стандартный port можно изменить в digestion.mcp; не допускайте конфликтов с другими published ports.

Сначала оставьте MEGA S4 выключенным и проверьте local inbox. Для S4 заполните YAML endpoint/region/bucket/prefix, включите источник, задайте MEGA_S4_ACCESS_KEY_ID/MEGA_S4_SECRET_ACCESS_KEY в .env и повторите render/up. Ключу источника нужны ListBucket/GetObject только нужного bucket/prefix; запись/удаление не используются. Эти ключи попадают только в food-sync, не в agents/MCP/replica.

Пример вызова Python MCP client:

```python
import asyncio, os, httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

async def main():
    async with httpx2.AsyncClient(
        headers={"Authorization": "Bearer " + os.environ["FOOD_MCP_PRIVATE_TOKEN"]},
        trust_env=False, timeout=httpx2.Timeout(30, read=60)
    ) as http:
        async with Client(streamable_http_client("http://127.0.0.1:8091/mcp", http_client=http)) as c:
            result = await c.call_tool("food_catalog", {"trace_id": os.environ["TFW_TRACE_ID"]})
            print(result.structured_content)
asyncio.run(main())
```

Локальный stdio host запускает:
`/ABS/RELEASE/.venv/bin/python -m sve_runtime.food_cli --config /ABS/RELEASE/config/colony.yaml mcp --transport stdio`.
Задайте PYTHONPATH=/ABS/RELEASE и SVE_STATE_DIR=/ABS/STATE в env host. StdIO — доступ локального доверенного процесса; `--external` ограничивает его externally labelled traces.

## Проверенная копия

```bash
./colony.sh food backup
# Команда возвращает completed snapshot directory и manifest SHA-256.
./colony.sh food verify-backup /ABS/COMPLETED_SNAPSHOT
```

Снимок включает materials/digestions/CAS и trace mirror, нужный для проверки scope. SQLite копируется через backup API, CAS — независимыми байтами. Восстановление проверяет database integrity, файловые hashes и ссылки. Это food backup, а не полный PostgreSQL/Paperclip/Hermes/SLE operational restore.

В копию не включаются operational .env/provider/signing/source credentials. Частные оригиналы документов включаются; защищайте их как исходники. Стандартная копия хранится с ограниченными filesystem permissions; application-level encryption at rest не заявлено.

## Резервный узел: первая установка

Используйте отдельный каталог/сервер. Скопируйте релиз, выберите colony.paperclip-replica.example.yaml и создайте .env, содержащий ровно:

```dotenv
FOOD_MCP_PRIVATE_TOKEN=<scoped food key>
FOOD_MCP_EXTERNAL_TOKEN=<different scoped external food key>
TFW_HUMAN_TOKEN_SHA256=<primary verifier hash, 64 lowercase hex chars>
```

Не копируйте весь primary .env. Hash человека возьмите из runtime/food-mcp.env основного узла; сам человеческий ключ остаётся у оператора. Ключи food можно сохранить одинаковыми для доверенных primary/replica hosts или выдать отдельные и настроить клиентов.

```bash
cp config/colony.paperclip-replica.example.yaml config/colony.yaml
./colony.sh runtime-install
./colony.sh init
./colony.sh food restore /ABS/DOWNLOADED_SNAPSHOT /ABS/RELEASE/data/food-replica
./colony.sh up
```

Destination restore должен быть новым. Replica config отвергает integration/SLE writer profiles. Источники отключены, state mounted read-only, usage metering вынесен отдельно. При просроченном snapshot MCP не выдаёт материалы, healthz возвращает 503.

## Периодический pull

Настройте отдельного SSH-пользователя на primary с чтением каталога snapshots без доступа к operational secrets. На replica установите его ключ с permissions 0600 и заранее проверенный host key. Скрипт использует StrictHostKeyChecking=yes; он не принимает неизвестный host автоматически.

Для стандартного пути /opt/sve-colony и пользователя foodbackup на primary после создания snapshots directory:

```bash
sudo apt-get install acl
# Создайте foodbackup и установите только публичный ключ replica своим SSH-процессом.
sudo setfacl -m u:foodbackup:--x /opt/sve-colony /opt/sve-colony/backups
sudo setfacl -Rm u:foodbackup:r-X /opt/sve-colony/backups/food
sudo install -m 0644 deploy/sve-food-backup-read.service deploy/sve-food-backup-read.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now sve-food-backup-read.timer
```

Timer на primary даёт read/traverse ACL новым food snapshots каждые 5 минут: режим 0600/0700 при создании не гарантирует эффективное наследование read ACL сам по себе. Grants относятся только к food backup; не добавляйте foodbackup в docker/colony admin groups и не выдавайте ему чтение .env/runtime/authoritative state. Доступ по SSH ограничьте своим приватным каналом; для этого ключа отключите agent/port/X11 forwarding и PTY. Замените фиксированный path/user в unit при другой установке. Это permission template; его активация в вашей системе не выполнена сборкой релиза.

1. Скопируйте deploy/food_replication.example.yaml → deploy/food_replication.yaml и замените VPN адрес/paths.
2. Первично соберите/запустите replica service и выполните scripts/food_replica_pull.py --config deploy/food_replication.yaml.
3. Установите deploy/sve-food-replica-pull.service и .timer в свой systemd; enable timer.

Primary создаёт снимок каждые 6 часов; timer проверяет обновление каждые 15 минут. Pull скачивает завершённый LATEST по pinned SSH, проверяет копию, готовит новый state, останавливает только food-mcp, переключает каталог и проверяет health. Если новая копия не стартовала, возвращает предыдущую; при ошибке переключения каталога снова запускает прежнюю. Process lock не допускает одновременные ручной и timer pull. Скрипт отказывается работать на primary.

При добавлении replica в Ansible inventory используются отдельные replica YAML/.env.food-replica и colony_start_services=false до первой restore. Файлы .env.*, originals inbox и runtime state исключены из копирования исходников.

## Ёмкость и восстановление основного сервиса

600 GB основного диска не помещаются целиком на 300 GB резервного. Preset ограничивает один food snapshot 80 GiB, оставляет запас диска; incoming/staged/current копии требуют дополнительного места. Задайте лимиты под реальный корпус, retention и disk mount. Крупный корпус требует большего backup storage или отдельного архива.

Не запускайте два integration writers над одним SQLite/CAS и не размещайте рабочий SQLite на NFS. Read-only mirror не является автоматическим failover приложения. Для восстановления writer нужны полный согласованный backup SVE PostgreSQL, authoritative trace/SLE state, ключи, receiver/outbox reconciliation и выключенный прежний writer. Food mirror служит чтению/резервированию материалов; он не раздаёт authority автоматически.

Live проверка Contabo, MEGA credentials, Docker/native Paperclip/Hermes и SSH offsite transfer выполняется в вашем окружении. В релизе есть локальный проверяемый demo и точный TEST_REPORT_v1_2.md; успешный локальный restore не подменяет реальный VPS boot.

Для установленного primary запустите `SVE_CONFIG=config/colony.contabo.example.yaml .venv/bin/python scripts/live_acceptance_v12.py`. Указанный runtime acceptance preset содержит только gates `runtime_contract`, `artifact_integrity`, `replay_equal`, `effect_escrow` и не заменяет authoritative production config работающих сервисов. Скрипт создаёт отдельную Wasm probe task с текстовой «едой», одобряет её план по операторскому ключу, проверяет реальный MCP/read и исходные байты, replay и удержанный escrow, затем прикрепляет environment evidence. Live policy trace берётся самим integration service из production config; при научных required gates технический probe остаётся `RF` до отдельного доказательства этих gates. Скрипт не делает модельных/платных вызовов, не принимает результат и не отправляет внешние действия. Содержательные научные gates нельзя заменить этими техническими checks.
