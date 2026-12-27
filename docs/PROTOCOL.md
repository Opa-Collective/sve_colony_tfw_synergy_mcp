# Протокол работы муравейника

Документ задаёт фактический TFW/Hive protocol текущего checkout. Общий TFW lifecycle и Hive mission связаны, но human acceptance после `candidate_ready` остаётся отдельной операцией.

## TFW lifecycle

1. Оператор выбирает material hashes и создаёт TFW draft.
2. Runtime фиксирует plan, packet, config digest, budget и food snapshot.
3. Владелец читает originals и одобряет plan; до этого execution запрещён.
4. Worker получает lease и создаёт immutable candidate artifact.
5. Оператор прикладывает subject-bound evidence.
6. Отдельный reviewer проверяет exact candidate и evidence.
7. Владелец принимает или отклоняет результат.

TFW состояния: `TS_DRAFT → ONB → RF → REV → DONE`. Ошибка переводит trace в `BLOCKED`, отказ — в `REJECTED`. Изменение frozen plan требует нового trace с predecessor reference.

## Hive mission

Mission YAML содержит только `name`, `objective`, необязательные owner/data/risk/budget fields, constraints, `stages`, optional schedule и food refs. `require_food_refs: true` запрещает создание mission без непустого глобального `food_refs`. Требуется минимум две упорядоченные стадии, а последняя должна содержать AntClass с ролью `verifier`.

```yaml
name: small-calibration
objective: Verify one bounded hypothesis without changing canonical state.
data_class: external
max_cost_usd: 1
stages:
  - id: probes
    ants:
      - class: architect
        objective: Analyze the bounded question.
        attempt_key: calibration:bounded-question
      - class: historian
        objective: Identify prior outcomes and missing provenance.
        attempt_key: calibration:history
  - id: verification
    ants:
      - class: verifier
        objective: Verify sealed results and proposed checks.
        attempt_key: calibration:verification
```

`hive create` валидирует AntClass, `max_parallel`, устойчивый `attempt_key`, data class и структуру стадий. `hive step` создаёт и одобряет bounded TFW trace для каждого packet через human token, поэтому `step` запускает только человек (не cron и не scheduler). `max_cost_usd` миссии — общий бюджет: каждый packet получает долю `max_cost_usd / ant_slots` (участники плюс их Socratic tails), не больше `roles.<role>.max_cost_usd`. Partial trace ID сохраняется, поэтому повторный `step` продолжает создание после сбоя вместо создания скрытого дубля.

Все first-pass packets стадии отправляются до первого task-status wait. Runtime ждёт terminal status, запечатывает exact result, запускает tails при fan-out и только затем открывает следующую стадию. Это orchestration fan-out; один локальный worker фактически выполняет очередь последовательно.

## Результат каждого муравья

Hive task обязан вернуть один короткий JSON object:

```json
{
  "conclusion": "...",
  "verification_steps": ["..."],
  "checks_run": ["..."],
  "unchecked": ["..."],
  "uncertainty": ["..."],
  "counterexamples": ["..."],
  "blind_spots_request": "What relevant issue did I miss?",
  "task_reframe": ["как поставить саму задачу лучше; неучтённые инструменты и подходы"]
}
```

`task_reframe` — Сократовский принцип «я знаю, что ничего не знаю»: любой муравей может вскрыть, что задача поставлена не лучшим образом или упущены решения и инструменты. Непустые предложения собираются в `mission.reframes` для человека.

**Муравьи — экземпляры классов.** AntClass (`config/ants.yaml`) — класс эквивалентности; в стадии `count: N | auto | max` порождает экземпляры `SVE-<CLASS>-1..N` (заглавными; класс = агент Paperclip `SVE-<class>`) (auto = `optimal`, max = `max_parallel`), каждый со своей задачей, trace и claim. Socratic tail экземпляра называется `SVE-<CLASS>-<i>-TAIL`.

**Параллельность.** Integration крутит `gateway.max_concurrency // 2` независимых дорожек (лизинг из colony-api); остальные слоты шлюза остаются для вложенных Hermes/food вызовов. Hermes-классы ограничены одним запуском на инстанс.

Схема передаётся в системном промпте LLM и Hermes; обрамление ```` ```json ```` допускается. Если ответ не проходит схему, исходный текст сохраняется в result artifact (`proposal`, `protocol_error`), стадия блокируется, а попытка записывается в память как `negative_result`.

`checks_run` содержит только фактически выполненные проверки. `verification_steps` даёт краткие инструкции следующему муравью или человеку, а невыполненная работа остаётся в `unchecked`. Каждое list field ограничено 20 непустыми строками, каждая строка — 2000 символами; `conclusion` и `blind_spots_request` — 4000 символами.

Worker строго валидирует envelope при завершении Hive task. Отсутствующие/неверные fields приводят к quarantined task; при seal malformed либо quarantined/cancelled result сохраняется как negative outcome и блокирует mission. Runtime хранит exact artifact и только validated subset protocol.

## Двухпроходный Socratic tail

Если на стадии больше одного member, Hive сначала запечатывает все независимые результаты. Затем каждый member получает отдельный tail task с:

- собственным `sealed_first_pass`;
- exact artifact и protocol каждого peer;
- обязательным сравнением всех peer passes.

Tail возвращает обычный envelope и три дополнительные list fields:

```json
{
  "missed": ["..."],
  "contradictions": ["..."],
  "additional_checks": ["..."]
}
```

Следующая стадия заблокирована до terminal tails. Первый ответ остаётся неизменным. Текущий протокол не группирует peers и не применяет quorum: malformed или missing result блокирует mission.

## Final verifier

Финальная стадия обязана включать отдельный `verifier`. Его packet получает sealed upstream results и список provider families builders, чтобы worker применил существующее правило независимого provider-family routing. Если совместимого независимого route нет, задача должна остановиться явно.

`candidate_ready` означает только завершение bounded mission. Hive не выполняет TFW review/accept, SLE promotion, deployment или external effect.

## Общая память попыток

После terminal result Hive добавляет PostgreSQL claim типа `experiment` или `negative_result`. Claim включает точный artifact, task status, outcome и validated protocol. Поиск следующей попытки выполняется по точному сочетанию:

```text
attempt_key + data_class
```

Совпавшие claims входят в packet как `semantic_memory`. Наличие `negative_result` требует непустого `repeat_rationale`. Semantic/fuzzy retrieval, concept equivalence и automatic invalidation пока отсутствуют: разные ключи не считаются одинаковой попыткой.

## Первый калибровочный запуск

Используйте [готовую mission](../examples/hive/first_calibration.yaml). Она только читает и рассуждает, содержит fan-out, Socratic tails, final verifier и контролируемый повтор exact negative attempt.

```bash
./colony.sh hive create examples/hive/first_calibration.yaml
./colony.sh hive list
./colony.sh hive status MISSION_ID
./colony.sh hive step MISSION_ID
```

После выполнения поставленных tasks повторяйте `status` и `step`, пока mission не станет `candidate_ready` либо `blocked`. Проверьте:

1. одна стадия поставила все first-pass tasks до ожидания;
2. каждый result содержит обязательный envelope и artifact;
3. у каждого участника fan-out есть tail с exact peer inputs;
4. final verifier получил sealed upstream results;
5. повтор negative `attempt_key` получил prior claim и имеет rationale;
6. mission journal проходит integrity check после перезапуска CLI.

Для чистого повторного эксперимента используйте новые attempt keys. Тот же negative key без rationale должен fail fast.

## Feedback boundary

[Feedback example](../examples/hive/feedback_candidate.yaml) принимает только `schedule: {interval_hours: N, candidate_only: true}`. После готовности Hive записывает `next_due`, но daemon или автоматического запуска нет. Оператор вручную создаёт следующий bounded run и отдельно решает, реализовывать ли candidate.

Self-feed и Janitor создают предложения. Изменения kernel, AntClass schema, memory policy, security boundary, secrets, fleet placement и destructive migration требуют отдельного human gate.
