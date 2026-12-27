# SLE runtime v1.1 / P0

Конкретная реализация bounded task shadow на основе SLE preprint v1.3, без заявления полного соответствия. SVE отвечает за verification/authority; TFW — за выбранный след и человеческое продолжение. Новый adapter использует SQLite вместо native TFW Git/YAML authority.

## Транзакция

TraceStore.accept держит BEGIN IMMEDIATE. Проверяются review/evidence/config epoch, точные trace/plan/result/candidate, expected_head, body hashes, connector grants и отсутствие незавершённых действий прежнего project commit. Затем подтверждается PostgreSQL task decision. Ed25519 certificate, CAS head, outbox и trace DONE записываются в одной локальной SQLite-транзакции.

Если remote ack прошёл, а локальный commit упал, head/outbox/DONE не выпускаются. Acceptance retry проверяет тот же результат и reconciles уже completed task. Распределённой транзакции нет. Прямой approve через низкоуровневый Colony API не выпускает локальные SLE actions. Head включает branch trace/parent, поэтому даже no-op body на новой ветке меняет identity; ABA через обычный API не возникает.

Одна активная ячейка на local disk, SQLite serialization + CAS + process lock. NFS, active-active, copied stores, HA/failover/witnesses/P2P не реализованы.

## Core-Wasm JSON ABI

Binary Core Wasm, без импортов, экспортирует memory, alloc(i32)->i32 и run(i32,i32)->i64. Host пишет UTF-8 canonical JSON после bounds check. Upper 32 bits результата — output pointer, lower 32 — byte length. Возврат: exactly state/outputs/effects. Artifact: portable relative path, media_type и content или base64. Arbitrary guest references на host blobs запрещены. Проверяются типы функций, память, длина, JSON duplicate/nonfinite values.

Input содержит task input, live state/manifest, food excerpts и утверждённый plan. Это explicit semantic state, не snapshot linear memory: каждый run создаёт свежий module instance. Wasmtime 49.0.0 pinned; fuel, memory и отдельный child wall deadline. Threads, memory64, multi-memory, Component Model, GC/function references, exceptions, tail calls, stack switching и SIMD отключены. Linux child имеет CPU/address-space limits; reduced env не содержит credentials. Container CPU/memory/pids добавляют host limits.

Pure replay сравнивает canonical output hash при captured module/input/policy, не выпускает действия и не повторяет model calls. Это проверка данного вычисления, не научная oracle или воспроизводимость LLM. WIT Component Model, transparent live request fork и произвольное native-исполнение не реализованы.

## Escrow

| State | Значение |
|---|---|
| candidate manifest | Объявленные действия удерживаются, outbox отсутствует |
| queued | Signed acceptance и local release committed |
| claimed | Durable single dispatch claim, HTTP может быть in flight |
| succeeded | Transport receipt либо documented human reconciliation |
| uncertain | Потерянный ответ/сбой/interrupted claim; без automatic replay |
| cancelled | Human cancellation; journal сохранён |

Только fixed named HTTP POST connectors. Endpoint/token/privacy/idempotency — frozen operator config; URLs от модели запрещены. Grant: payload.effect_permissions. Exact payload проверяется при review/acceptance. Receiver получает стабильный Idempotency-Key и certificate identity; redirects отклоняются. Очерёдность внутри manifest сохранена; unresolved project outbox блокирует следующую promotion.

HTTP 2xx — transport success, не доказательство бизнес-успеха. Receiver отвечает за idempotency. При uncertainty: investigate → delivered/retry/cancel; retry требует configured contract и прежний key. Startup recovery после exclusive process lock переводит interrupted claims в uncertain. Universal exactly-once, automatic compensation и rollback escaped effect не обещаются.

## Trust

Ed25519 и pinned public key удостоверяют local issuer/manifest. Shared human-token writer names — attribution, не separate authenticated identities. Triggers/hash chains защищают обычную API-мутацию и выявляют несогласованность. Администратор с DB/key access вне этой границы; remote witness отсутствует.

Managed offline Hermes пишет кандидаты, проекты read-only, inference идёт через budget gateway. SLE config отвергает external Hermes, direct Internet и unrestricted toolsets. Inference costs регулируются отдельно от business-action escrow. Legacy workers исключены из trace-authorized пути. Подключение нового tool/connector требует проверки его capability boundary.
