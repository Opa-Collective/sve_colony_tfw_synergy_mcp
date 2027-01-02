# TFW | SVE | TFW–SVE | Others — широкий контекст v1.1

Дополнение релиза v1.2: Synergy теперь связывает источник → сохранённый оригинал → неизменяемые цитируемые фрагменты → MCP/задачу → результат. Конкретная версия «еды» входит в одобряемый план; человек видит оригиналы, агент читает только закреплённый набор порциями. Есть local/S3 ingestion, CPU lexical search и проверяемая read-only food replica. Ни поиск, ни MCP, ни согласие агентов сами по себе не подтверждают истинность документа. Таблица ниже сохраняет более широкий контекст v1.1, механизмы которого остаются в v1.2.

Основание: приложенный TFW starter 3.8.1 и его Philosophy of Trace/Project North Star, SVE License v7.0 и материалы SVE, весь SLE preprint v1.3 (47 страниц), исходный SVE Colony v0.9 и фактически реализованный v1.1. SVE — рамка проверки и ответственности; SLE — относящаяся к ней архитектурная программа исполнения. Их следует различать. Под Others понимаются разные классы решений, а не один универсальный соперник. Нет проведённых здесь сравнительных бенчмарков или доказательства превосходства.

## Четыре позиции

| Критерий | TFW | SVE / связанная SLE-программа | SVE × TFW Synergy v1.1 | Others |
|---|---|---|---|---|
| Главный вопрос | Как сохранить смысл, границы и продолжение совместной human–AI работы? | Что проверено, кто вправе принять изменение и какие последствия допустимы? | Как соединить эти контракты в работающей self-hosted ячейке? | Оркестрация, coding, workflow, observability, deployment или изоляция — разные задачи |
| Центральная единица | Выбранный durable Trace; purpose/value/task/context/decision/result/continuation | Проверяемая гипотеза/артефакт, основание решения и authority/effect boundary | Frozen plan/config + candidate + evidence/review + signed body commit | Graph state, workflow history, spans, issue, code change, rollout или sandbox module |
| Человек | Сохраняет цель, легитимную власть, judgment, acceptance и stop responsibility | Определяет ценности/критерии, принимает проверенные основания и ответственность | Human-token разрешает план/решение; actor strings — attribution | HITL часто доступен; степень enforcement зависит от интеграции |
| След | Selected material context, не весь чат и не hidden chain-of-thought | Источники, реальные проверки, ограничения, отрицательные результаты | Append-only journal, scope/result identities, export с intent/result/review/certificate/capsule | Логи/spans/history полезны, но purpose/acceptance contract не всегда их цель |
| Истина и проверка | Записанный claim не становится истиной; Gate и Evidence различаются | Содержательная проверка/воспроизводимость; согласие моделей не oracle | Evidence строго связано с plan/result; domain gates задаёт владелец | Eval/test frameworks проверяют выбранные метрики; ограничение oracle сохраняется |
| Исполнение | Методология не привязана к vendor/runtime, применима к software/research/writing/design | SLE предлагает live semantic state, shadow branches, explicit promotion и escrow | Реальный Core-Wasm/LLM/Hermes, explicit state/body, task shadow и локальный CAS | Есть зрелые graph/workflow/agent/rollout runtimes |
| Внешние действия | Отобранные release/effect основания, человеческая легитимность | Class-II effect escrow и подтверждённое основание выпуска | Fixed HTTP connector, frozen grant, exact manifest, Ed25519 release/outbox, uncertainty reconciliation | Outbox/idempotency/approvals существуют отдельно; связать их с trace — работа интегратора |
| Еда / тело | Доменная независимость: материалы и результаты любой интеллектуальной работы | Артефакты/свидетельства/состояния, с доменными контрактами проверки | Dialogue/PDF/ZIP/text/binary/Wasm/hybrid → software/article/data/PDF/hybrid manifest | Часто сильнее специализированные connectors, parsers, editors и builders |
| Продолжение / knowledge | Verified knowledge может накапливаться; сырой note не knowledge | Проверенное знание сохраняет условия применимости | Trace переносится; knowledge disposition остаётся explicit human consolidation | Память/RAG помогают извлечению, но сами не дают acceptance authority |
| Цена | Proportional discipline; economics учитывает ресурсы и неопределённость | Цена ошибок, проверки, риска и ответственности | Gateway call/token/task budgets; локальный CPU/человек/подписки не объявлены invoice/ROI | Зрелые billing/observability инструменты могут дать более полную экономику |
| Граница v1.1 | Native Assisted/Full starter независим и сохранён | SLE preprint — blueprint, не доказанная универсальная платформа | Одна P0-ячейка, no HA/P2P, no native Full schema claim, no safety certification | Для HA/distributed workflow/deploy maturity лучше использовать профильные продукты |
| Лицензия | MIT, Sanzhar Aubakirov | SVE License v7.0 по требованию автора | Новая работа SVE v7.0; исходные TFW MIT права/notice сохранены | Зависит от конкретного проекта, модели и сервиса |

## В чём синергия

TFW даёт устойчивую человеческую часть: зачем работа нужна, кто и что вправе делегировать, что принято, что осталось неизвестным и какой следующий шаг разрешён. SVE добавляет систематическую проверку и видимую границу полномочий. SLE ставит вопрос о том, как воплотить её в execution: кандидат существует рядом с live state, а изменение власти и выпуск эффекта требуют отдельного основания.

v1.1 связывает это конкретно: утверждённый plan/config нельзя молча заменить; факт выполнения Wasm не даёт права publication; review относится к точному result и evidence; commit подписывает manifest; та же local transaction двигает live pointer и выпускает outbox. Handoff включает grounds и executable replay material. Это полезная композиция существующих идей, а не установленная новизна каждого компонента.

Еда сохраняется как оригинал отдельно от нормализации. Чат содержит исходный материал, но не становится организационной памятью автоматически. PDF имеет отдельный hash и excerpt limits. Софт-пакет не получает право установки через ingestion. Hybrid input наследует private-label. Body может содержать код, статью и данные одновременно; принятие runtime manifest не доказывает достоверность статьи или correctness всего software. Для каждого компонента нужны соответствующие acceptance criteria.

## С чем сравнивать предметно

| Решение / класс | Что уже умеет | Отношение к v1.1 и когда выбирать |
|---|---|---|
| LangGraph | Stateful agent graphs, durable execution, persistence и HITL | Сильный вариант для сложного agent state/routing; выбранный human trace и business-effect authority интегратор добавляет под свой контракт |
| CrewAI Flows | Structured workflow state, routing, события и persistence | Удобен для orchestration; многoагентность сама по себе не устанавливает независимость свидетельств |
| Paperclip | Организация агентной работы, issues/roles/budgets/approvals | Уже компонент этой сборки. v1.1 добавляет frozen intent, material/result identities и local body/effect authority; не заменяет его продуктовые возможности |
| Hermes / OpenHands | Agent tools и работа с software; у Hermes свой runtime/memory | Исполнитель и candidate tools. Managed offline Hermes здесь ограничен; OpenHands можно адаптировать отдельно, но его unrestricted tools нельзя автоматически считать escrowed |
| Temporal | Durable workflow history/replay и distributed execution | Предпочтителен для зрелого distributed workflow/HA. Replay orchestration не делает внешние Activities автоматически exactly-once; receiver/idempotency остаются существенны |
| Argo Rollouts | Canary/blue-green deployment, progressive traffic/analysis | Уместен для живых Kubernetes rollout. Этот v1.1 не реализует transparent traffic shadow/canary и не заменяет Argo |
| Debezium transactional outbox | Связь DB transaction и публикации событий через CDC | Зрелый механизм доставки. В v1.1 outbox связан с local signed acceptance и subject-bound trace, без CDC/cluster maturity |
| Wasmtime | Изоляция и bounded WebAssembly execution | Фундамент исполнителя v1.1. Сам sandbox не определяет human intent, научную истину или право на внешнее действие |
| Langfuse / observability | Tracing/evaluation/metrics agent/model runs | Полезное дополнение для diagnosis/evals; selected Trace сохраняет основания и продолжение другого уровня |
| AI Scientist | Автоматизация частей исследовательского цикла | Ближе по научным сценариям. Сравнивать надо по воспроизводимым открытиям/ошибкам/стоимости, а не числу агентов или красивому report |
| Git/CI + approvals + ADR | Изменения, tests, audit и архитектурные решения уже доступны | Для небольшой software-задачи это может быть дешевле и достаточнее; v1.1 нужен, когда важна объединённая граница food/body/authority/effects |

Эти характеристики основаны на первичных описаниях, не на здесь проведённых head-to-head экспериментах. «Нет готового контракта в коробке» не означает, что другое решение нельзя настроить аналогично.

## Что уже сделано относительно более широкого SLE

| Механизм SLE | v1.1 |
|---|---|
| Semantic live/shadow state | Explicit accepted body + task-local candidate, immutable snapshots |
| Deny-by-default guest authority | No Wasm imports/WASI; grants и acceptance вне guest |
| Class-II escrow | Concrete fixed HTTP manifests, held → signed release/outbox → claimed/receipt/uncertain |
| Signed commit + local CAS | Ed25519 pinned cell identity; body head, trace DONE и release atomic locally |
| Replay capsule | Captured pure Core-Wasm module/input/policy/output hash; offline replay без actions |
| Transparent app-request shadow fork | Не реализован; есть bounded task shadow |
| Полный WIT/Component Model ABI, arbitrary app linear memory | Не реализован; concrete Core-Wasm JSON ABI и explicit state |
| P1/P2 HA/fencing/witnesses/P2P evidence exchange | Не реализованы; P0 process lock/local disk, no global authority claim |
| Universal oracle / critical infrastructure | Не реализованы; domain-specific evidence и human responsibility |

Положение preprint «zero rollback» применимо к uncommitted candidate до escape внешних эффектов. Уже выпущенное действие требует repair/compensation/new trace, не магического отката. Указатель может меняться малым metadata update; полная revalidation, projection rebuild и effect latency не становятся O(1) от этого факта.

## Перспективность и проверка гипотезы

Перспективна единая видимая цепочка: purpose → bounded permission → inspected result → explicit promotion → controlled effect → continuable trace. Особенно для небольших self-hosted исследовательских/инженерных групп, где меняются модели, люди и форматы результатов. Выгодa будет заметна, если уменьшаются потерянный контекст, повторные ошибки и escaped actions при приемлемой цене проверки.

Ограничения существенны: человек всё ещё задаёт хорошие критерии; reviewers могут ошибаться коррелированно; одинаковый replay не гарантирует правильного вывода; receiving APIs обладают своими failure semantics; v1.1 добавляет эксплуатационную сложность и локальную single-point authority. Нативный TFW проще внедрять, специализированные Others зрелее в своих областях. Практичный первый продукт — bounded research/engineering workbench; критическая инфраструктура остаётся исследовательской программой.

Для честного сравнения возьмите один сценарий при одинаковых inputs/models/budget: обычный agent + Git/CI, тот же с TFW, тот же с SVE-проверками и v1.1. Измеряйте полезные подтверждённые outputs, время нового участника на handoff, escaped effects, false accept/reject, rework, человеческое время и полную стоимость. Локальные runtime tests — проверка реализации, не такой benchmark. Последняя точная численность тестов приведена в TEST_REPORT.

## Источники и версия сравнения

- Приложенный SLE v1.3, Artiom A. Kovnatsky: все 47 страниц, особенно §§2–3, 10–12, 16–18, 20–23; hash в PROVENANCE.json.
- TFW 3.8.1 / Sanzhar Aubakirov: неизменённый supplied starter, .tfw/README.md (Philosophy/North Star), conventions/workflows/economics; https://github.com/saubakirov/trace-first-starter.
- SVE и текст v7.0: https://archive.org/details/sve-meta-license-v-7-0; canonical registry https://codeberg.org/skovnats/sve-archive/src/branch/master/sve-license-registry. Новый registry record этим build не опубликован.
- LangGraph: https://docs.langchain.com/oss/python/langgraph/overview; CrewAI: https://docs.crewai.com/en/concepts/flows.
- Temporal: https://docs.temporal.io/workflow-execution; Argo: https://argo-rollouts.readthedocs.io/en/stable/features/canary/.
- Debezium: https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html; Wasmtime: https://docs.wasmtime.dev/security.html.
- OpenHands: https://github.com/OpenHands/OpenHands; Langfuse: https://github.com/langfuse/langfuse; AI Scientist: https://github.com/SakanaAI/AI-Scientist.
- Paperclip: https://github.com/paperclipai/paperclip; Hermes: https://github.com/NousResearch/hermes-agent.

Проверка первичных материалов: 04.10.2026. Runtime conclusions относятся к поставляемому v1.1, не ко всем возможным реализациям SVE/TFW.
