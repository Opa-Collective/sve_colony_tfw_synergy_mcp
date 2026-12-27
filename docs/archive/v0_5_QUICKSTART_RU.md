# SVE Colony Seed v0.2 — короткий практический запуск

## 0. Что где хранить

Рекомендуемый минимум:

- **Git / Forgejo** — исходники, спецификации, work packets, Ansible;
- **PostgreSQL** — ledger, tasks, claims, reviews, human decisions, certificates;
- **локальный content-addressed artifact cache** — быстрый runtime cache;
- **S3-compatible object storage (например MEGA S4)** — большая сырая «еда», архивы старого кода, PDF, datasets, snapshots и резервные копии;
- **NATS** — рабочая шина/нервная система, но не единственная истина.

Не храните секреты/API keys внутри Food. Для чувствительных материалов используйте клиентское шифрование до загрузки в внешний object storage.

## 1. Разложите серверы по ролям

Один физический сервер может иметь несколько ролей.

Пример:

```yaml
core-a:        [core]
compute-1:     [worker]
compute-2:     [worker, llm, consortium]
witness-1:     [worker]   # warden,historian
```

`core` держит PostgreSQL/NATS/API/UI. Большие Contabo — расходные workers. На `llm` живёт gateway/local model. `consortium` запускает независимых рецензентов и adjudicator.

Скопируйте:

```bash
cp ansible/inventory.example.yml ansible/inventory.yml
cp ansible/group_vars/all.yml.example ansible/group_vars/all.yml
```

Замените VPN IP и секреты. Секреты лучше держать в SOPS/age или Ansible Vault, не в Git.

## 2. Настройте модели

```bash
cp config/models.example.yaml config/models.yaml
cp config/litellm.example.yaml config/litellm.yaml
cp config/consortium.example.yaml config/consortium.yaml
```

В `litellm.yaml/.env` задайте реальные model IDs/API keys.

Практичная маршрутизация:

- `local-fast` — extraction/dedup/tagging;
- `cheap-cloud` — обычные scouts/builders;
- `strong-code` — сложный Rust/архитектура;
- `strong-math` — математика/численные проверки;
- `reviewer-a..d` — разные **base-model families**;
- `adjudicator` — сильный финальный синтезатор (можно Claude).

OpenRouter можно использовать как транспорт, но если через него вызывается Claude, `provider_family` всё равно должен быть `anthropic`, иначе вы искусственно удвоите «независимость».

## 3. Поднимите Colony

Сначала локально или на Core A:

```bash
cp .env.example .env
# заполнить токены / DB / model keys

docker compose --profile core --profile llm --profile consortium up -d --build
```

Через Ansible на сетке:

```bash
ansible-galaxy collection install -r ansible/requirements.yml
ansible-playbook -i ansible/inventory.yml ansible/site.yml
```

UI: `http://<VPN-IP-core>:8080/ui/`

## 4. Куда класть «еду»

### Локальная еда

```bash
python3 tools/food_ingest.py \
  --api http://<core>:8080 \
  --token "$COLONY_API_TOKEN" \
  --path /data/FOOD \
  --tag research-corpus
```

Можно дать:

- PDF;
- md/txt/tex;
- диалоги с AI;
- старые Rust/Python/MATLAB пакеты;
- TODO/roadmaps;
- отрицательные результаты;
- противоречащие версии идей.

Оригинал всегда хранится как immutable artifact; извлечённый текст — отдельный производный объект.

### MEGA S4 / другой S3-compatible Food Lake

Создайте bucket, например `sve-colony-food`, и prefix `food/inbox/`.

Загрузка:

```bash
python3 tools/s3_food_sync.py push \
  --path /data/FOOD \
  --bucket sve-colony-food \
  --prefix food/inbox \
  --endpoint-url "$S3_ENDPOINT_URL"
```

Затем ingestion из bucket:

```bash
python3 tools/s3_food_sync.py pull-ingest \
  --bucket sve-colony-food \
  --prefix food/inbox \
  --endpoint-url "$S3_ENDPOINT_URL" \
  --api http://<core>:8080 \
  --token "$COLONY_API_TOKEN"
```

Для старого code tree сначала полезно сделать snapshot:

```bash
python3 tools/tree_snapshot.py /path/to/old-project
```

## 5. Как ставить цель

Цель = Work Packet. В ней должно быть 5 вещей:

1. **objective** — что хотим получить;
2. **sources** — на какой Food/code/evidence опираться;
3. **allowed/forbidden tools**;
4. **acceptance criteria** — что означает успех;
5. **risk + budget**.

Пример:

```yaml
kind: phase_svd_improvement
role: builder
objective: >
  Уменьшить wall-time Phase-SVD на matrices family X без статистически
  значимого ухудшения reconstruction error, orthogonality и peak RSS.
complexity: high
risk: medium
acceptance:
  - cargo test passes
  - reconstruction error non-inferior
  - orthogonality non-inferior
  - wall-time improves or is non-inferior
  - independent reproduction exists
payload:
  baseline: phase-svd:v0.3
  hard_gates:
    status: unknown
max_cost_usd: 15
```

Отправить:

```bash
python3 tools/task_submit.py examples/work_packets/phase_svd_improve_v0_2.yaml
```

## 6. Как работает согласование

После executable/statistical tests создайте/передайте task роли `consortium`. `consortium-worker` автоматически:

1. вызывает независимых reviewers;
2. считает agreement/disagreement;
3. отдаёт anonymized reviews adjudicator'у;
4. никогда не позволяет модели отменить failed hard gate;
5. кладёт decision packet в UI;
6. ждёт ваш **Approve / Quarantine / Reject**.

В v0.2 человеческий клик — default для canonical promotion. Позже низкорисковые классы можно автоматизировать, но только после собственного field evidence.

## 7. 4 стартовых примера

### A. Colony улучшает саму себя

```bash
python3 tools/bootstrap_colony.py --api http://<core>:8080 --token "$COLONY_API_TOKEN"
```

Ядро становится Food; агенты могут предложить patch, но self-modification требует независимой проверки + Human approval.

### B. Phase-SVD

Дайте current repo + 1–2 старые версии + paper/notes. Сначала anatomy/dedup, затем один узкий objective: быстрее при неухудшении error/RSS.

### C. Графовые bottlenecks

Загрузите code + benchmark graphs. Разбейте jobs по shards. Worker death должен лишь истечь lease и перекинуть shard другому worker'у.

### D. Огромный архив идей

Не кормите 5000 страниц одной задачей. Загрузите весь corpus как Food, затем поставьте первую цель только на `digestor`: extract typed claims + duplicates + contradictions + supersession + residuals. После этого отдельный Architect строит DAG и лишь потом создаёт coding tasks.

## 8. Главное правило эксплуатации

**Модель не получает право на действие потому, что звучит уверенно.**

```text
Food -> Claim -> Task -> Candidate -> Tests -> Stats -> Independent Reviews
     -> Adjudication -> Human Gate -> Certificate -> Promotion
```

Hard test/statistical failure => Quarantine независимо от голосования моделей.
