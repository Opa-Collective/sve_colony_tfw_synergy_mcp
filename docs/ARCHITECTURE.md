# Архитектура SVE × TFW Synergy

Документ отделяет фактический runtime от следующего этапа дизайна. Метки **работает**, **частично** и **проект** относятся к текущему checkout.

## Границы системы

SVE фиксирует исходные материалы и план, получает candidate, прикладывает evidence и оставляет каноническое решение человеку. Входные документы и сообщения считаются данными. Модель не может одобрить свою работу, повысить полномочия, развернуть результат или выпустить внешний effect.

Основной путь:

```text
originals → immutable food snapshot → approved TFW plan → SVE task
          → candidate artifact → evidence → separate review
          → human acceptance → optional SLE promotion/effect dispatch
```

Hive добавляет ограниченную оркестрацию:

```text
mission YAML → ordered stages → stage fan-out → sealed results
             → reciprocal Socratic tails → next stage
             → separate final verifier → candidate_ready
```

Одна локальная P0-ячейка владеет TFW/SLE SQLite, ключом подписи, project head и effect outbox. PostgreSQL хранит очередь, артефакты, события, решения и Hive claims. Hive snapshot и hash-chained mission journal находятся в локальном `hive.sqlite3`.

## Что реализовано

| Область | Статус | Реализация и граница |
|---|---|---|
| Неизменяемые originals и food snapshots | работает | CAS, checksum, append-only digestion/chunks/snapshots, task-scoped read grants |
| TFW trace | работает | frozen plan, hash-chained journal, candidate/evidence/review lifecycle |
| Очередь | работает | PostgreSQL lease с `SKIP LOCKED`, expiry и проверкой владельца |
| Исполнение | работает локально | integration worker выбирает LLM, managed Hermes или bounded Core-Wasm |
| AntClass | работает для Hive | `config/ants.yaml`: class → role, runtime, capabilities, `max_parallel`; versioned OS/image/resource placement ещё не реализованы |
| AntRun | частично | каждый Hive member/tail получает отдельные task ID, TFW trace и result claim; отдельной сущности run с house/resource claim нет |
| WorkGraph | частично | Hive исполняет две или более упорядоченные стадии, fan-out, barriers, tails, final verifier и crash-resume; произвольного DAG, quorum/merge и автоматической декомпозиции нет |
| Общая память попыток | частично | append-only PostgreSQL claims ищутся по точным тегам `attempt_key` + `data_class`; negative retry требует rationale; fuzzy/embedding retrieval и invalidation relations отсутствуют |
| Протокол результата | работает для Hive | обязательный JSON envelope проверяется до продвижения стадии; malformed/quarantined result блокирует mission |
| Двухпроходный Socratic tail | работает для Hive | первый fan-out запечатывается; каждый участник получает точные peer artifact/protocol и возвращает `missed`, `contradictions`, `additional_checks` |
| Final verification | работает для Hive | последняя стадия обязана содержать `verifier`; routing получает provider families предыдущих builders |
| Feedback | частично | `candidate_only` schedule валидируется и после результата записывает `next_due`; daemon, автоматический повтор и promotion отсутствуют |
| Fleet | частично | inventory/deployment helpers существуют; Hive не выбирает house и не разворачивает distributed worker pool |

Hive отправляет все packets стадии до первого ожидания их статуса. Это даёт готовый fan-out, но текущий integration process содержит один последовательный worker. Реальное одновременное исполнение требует нескольких совместимых workers и пока не подтверждено.

## Модель муравейника

### AntClass

`AntClass` — класс эквивалентности исполнителей, а не долгоживущий агент. Текущий реестр проверяет роль, runtime, capabilities и предел членов одного класса на стадии. Следующий этап должен добавить версию контракта, OCI/OS/Wasm digest, model routes, data classes, CPU/RAM/GPU, timeout и input/output schemas.

Paperclip account и model alias являются интерфейсом и ресурсом класса. Они не являются экземпляром исполнения.

### AntRun

Один member или Socratic tail в Hive является task-scoped исполнением: он получает отдельный task, TFW trace, objective, `attempt_key`, bounded budget и immutable result artifact. Partial trace/approval сохраняется для продолжения после сбоя.

Целевая полноценная запись `AntRun` должна дополнительно фиксировать `run_id`, `attempt_id`, `class_id@version`, host, image/module/config/model digests, lease fencing token и resource claim. Interrupted run должен оставаться отдельной попыткой.

### WorkGraph

Текущий Hive graph — линейная последовательность именованных стадий. Все члены стадии ставятся в очередь до ожидания; следующая стадия открывается только после terminal results и, при fan-out больше одного, всех Socratic tails. Последняя стадия содержит отдельный verifier. Оператор продвигает mission командой `hive step`; автоматического planner нет.

Целевой WorkGraph может добавить зависимости DAG, class selector, house placement, quorum, merge policy и stop conditions. Свободное рекурсивное порождение задач запрещено; `allow_task_spawn` остаётся `false`.

### Houses и fleet

House — будущее место исполнения с ресурсами и trust zone. Scheduler должен учитывать capabilities, data class, CPU/RAM/GPU, locality и budget. Central PostgreSQL/API остаётся владельцем queue и claims, remote workers остаются stateless. Локальный SLE promotion остаётся single-writer; P0 SQLite нельзя разделять между узлами через NFS.

## Общая неизменяемая память

Hive пишет terminal outcome как append-only PostgreSQL claim с точным result artifact, validated protocol, status и outcome. Поиск перед запуском использует только точное совпадение тегов:

```text
hive-attempt:<attempt_key>
hive-data:<private|external>
```

Найденные claims передаются следующему task как `semantic_memory`. Если найден `negative_result`, повтор с тем же ключом запрещён без явного `repeat_rationale`. Это уже предотвращает буквальное повторение известного отрицательного пути.

Название поля не означает semantic search: embeddings, fuzzy match, нормализованный concept fingerprint, `supersedes` и `invalidates` пока отсутствуют. Поэтому оператор должен задавать устойчивые `attempt_key`; концептуально одинаковые попытки с разными ключами runtime не свяжет.

## Двухпроходный Socratic tail

Для стадии с несколькими members Hive исполняет два прохода:

1. Все независимые tasks создаются до первого status wait.
2. Их exact artifact и validated protocol запечатываются.
3. Для каждого member создаётся отдельный tail task с его первым проходом и точными peer results.
4. Tail обязан вернуть `missed`, `contradictions` и `additional_checks`.
5. Следующая стадия не открывается до terminal tail results.

Первый проход не переписывается. Peer content остаётся недоверенными данными, а согласие не заменяет evidence. Текущая схема передаёт всем participants все peer results; bounded peer groups/reducer для большого fan-out ещё не реализованы.

## Флот: муравей как подпроцесс

Два вида нагрузки — два пути.

| Муравей | Узкое место | Где исполнять |
|---|---|---|
| LLM (API) | лимиты/бюджет провайдера, не CPU | дорожки integration на primary (`gateway.max_concurrency // 2`); бюджет, память и журнал остаются у единственного writer |
| Вычислительный (Wasm, расчёты, тесты, без LLM) | CPU/RAM | stateless runner на любом доме флота |
| CLI-подписка (Codex/Claude/Copilot) | квота подписки, RAM | Paperclip-агенты; масштаб — больше агентов-экземпляров |

Муравей-процесс реализован: Муравейник `sve_runtime/anthill.py` на каждом доме (`../devops: ./fleet anthill`, systemd `sve-anthill`, пользователь без прав, муравьёв-дорожек = vCPU). Дорожка лизит из colony-api только роль `anthill` (задачи там появляются лишь после одобрения плана человеком), сверяет модуль с `module_sha256`, исполняет его в том же sandbox и отчитывается протоколом муравья с инструкцией replay. Primary в простое записывает результат в TFW теми же проверками, что и локальный старт (`reconcile_anthill`: одобрение, frozen plan, config epoch, точный packet). Дома получают только токен лизинга. Socratic tails для Wasm не создаются — детерминированный результат проверяется пересчётом на других домах (например, N реплик одного модуля обязаны дать один `output_sha256`, см. `examples/hive/fleet_replication.yaml`).

LLM-муравей получает модель экземпляра случайно из пула класса (`eligible()` роли ∩ необязательный `pool` класса) с seed «время миссии | имя муравья»; выбор заморожен в TFW packet и воспроизводим. Сначала берутся модели с `billing: subscription`, если хоть одна доступна; иначе — весь пул.

### Разделённая реальность (3+1 cross-fitting) и словарь

Wasm-муравей можно закрепить за домом: `wasm.house` превращает роль задачи в `anthill@<дом>`, её лизит только этот дом (TFW принимает суффикс лишь для Wasm-ролей). `wasm.gather: <ранняя стадия>` передаёт reduce-муравью выходы Wasm-муравьёв той стадии как `input.gathered`; hive перед этим сверяет каждый выход с хэшем, который сообщил его дом. Так строится map-reduce без общей памяти между домами.

Модуль `examples/wasm/lexicon` (`sve-lexicon/1`) — словарь колонии: по каждой модальности (текст, аудио, изображение, видео — любые целочисленные сигналы) он считает частоты атомов (слова; пары квантованных приращений сигнала), хэш-признаки и их целочисленную матрицу Грама с паспортом Phase Algebra (`trace`, `frob2`, `wedge_energy = e2(λ)`, эффективный ранг). Только целые числа — поэтому слияние частей точно (бит в бит) равно обучению на целом на любом доме. Миссия `scripts/lexicon_mission.py`: Отец задаёт разбиение, два Сына учат части `0/2` и `1/2` на разных домах, пара-реплика учит обе части на одном доме, Мать-свидетель учит целое; merge-муравей обязан получить `agree=true`, `replicas_identical=2`, обе партиции полные — иначе конфликт с именем части. Обучение по кусочкам: следующий раунд — новый `shard.set`, а прежний словарь подаётся как `base` (повторное обучение того же набора — конфликт). Это точная федерация достаточных статистик, а не усреднение весов (FedAvg); следующий шаг — SVD/Phase-Algebra разложение накопленной матрицы Грама в оси словаря.

## Feedback и самоулучшение

Hive принимает только schedule вида `interval_hours` + `candidate_only: true`. После `candidate_ready` он вычисляет `next_due`. Он не запускает mission по расписанию, не меняет runtime, не делает review/accept и не продвигает candidate.

Будущий безопасный цикл должен собирать signed release snapshot, negative/inconclusive outcomes, стоимость, latency, flaky results и human corrections; затем создавать bounded candidate и прогонять golden tasks/canary. Изменения kernel, class schema, security boundary или deployment всегда требуют решения человека.

## Неподвижные инварианты

- Originals, отрицательные результаты и evidence не удаляются и не переписываются.
- Provider endpoint не создаёт независимую model family.
- Final verifier отделён от builders; canonical acceptance остаётся за человеком.
- Private material не передаётся external model или недоверенному house.
- Tests, consensus и signatures не доказывают научную истинность автоматически.
- External effects проходят через connector grant и отдельный dispatch.

Команды находятся в [руководстве оператора](OPERATOR_RU.md), schemas и calibration flow — в [протоколе](PROTOCOL.md), конфигурация и архив — в [справочнике](REFERENCE.md).
