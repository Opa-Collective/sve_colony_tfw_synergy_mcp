# SVE × TFW Synergy — релиз v1.0.0

Релиз объединяет исполнение и доказательства SVE с сохранением цели, ограничений и продолжения работы по TFW. Основная лицензия — **SVE Meta-License v5.5**. TFW: **Sanzhar Aubakirov**, https://github.com/saubakirov/trace-first-starter, MIT. Полный текст и исключения третьих сторон: `LICENSE`, `THIRD_PARTY_NOTICES.md`, `docs/LICENSING_v1.md`.

## Быстрая проверка без сервера

```bash
./colony.sh validate
./colony.sh test
python3 scripts/synergy_demo.py --output demo-output
```

Демо проходит полный процесс с локальными HTTP/SQLite и явно обозначенными заглушками модели, Colony API и человеческой авторизации. Это проверка интеграционного контракта, а не проверка Contabo или настоящей модели.

## Contabo

1. Установите Docker Engine + Compose v2.30+; Python 3.11+ для CLI.
2. Выполните `./colony.sh init`. Общие настройки находятся в `config/colony.yaml`, секреты — в `.env`.
3. Выберите `config/colony.example.yaml`, `config/colony.api-only.example.yaml` или `config/colony.mac-inference.example.yaml` как основу `config/colony.yaml`. API-провайдеры требуют реальных ключей и явного разрешения внешней обработки.
4. Запустите `./colony.sh validate`, `./colony.sh doctor`, затем `./colony.sh up`.
5. Для локального inference: `./colony.sh models-pull`. Не обещается, что весь набор сервисов и модели поместится на любом тарифе: измерьте RAM, I/O и CPU.
6. Откройте интерфейсы через SSH/VPN: Colony `8080`, интеграция `8090`, Paperclip `3100`, Hermes `8642/8643`. Точные порты — в YAML.
7. Войдите в Paperclip, задайте локальный `PAPERCLIP_BOARD_TOKEN`, выполните `./colony.sh paperclip-provision`.
8. После реального запуска: `python3 scripts/live_smoke.py`. Скрипт использует только разрешённую локальную/private модель. Затем проведите реальный backup/restore и переноса на другой хост.

## Первая задача

```bash
./colony.sh goal examples/goals/phase_svd.yaml
./colony.sh tfw list
./colony.sh tfw status TRACE_UUID
./colony.sh tfw approve-plan TRACE_UUID
```

`goal` создаёт проект плана, без запуска модели. Прочитайте цель, ценность, ограничения, критерии и неизвестное до утверждения. `tfw amend TRACE_UUID plan.yaml` меняет только неутверждённый план. После утверждения цель, пакет и хэш конфигурации фиксируются; воркер возвращает кандидат, требующий проверки.

Форматы доказательств и review: `examples/tfw/`. Впишите фактические хэши плана/кандидата из `tfw status` и приложите реальные логи. Ни пример YAML, ни согласие моделей не означают PASS. Новый evidence отменяет достаточность предыдущего review.

```bash
./colony.sh tfw evidence TRACE_UUID evidence.yaml
./colony.sh tfw review TRACE_UUID review.yaml
./colony.sh tfw accept TRACE_UUID 'Проверены цель, результат и основания'
./colony.sh tfw export TRACE_UUID ./exports
```

Для Paperclip первый heartbeat создаёт черновик TFW и блокирует запуск. Утвердите план по указанному `trace_id`, затем снова активируйте назначенного агента. Изменение issue/исходного результата после утверждения блокирует исполнение. Возвращённый кандидат не запускается повторно автоматически.

## Что прочитать

- `docs/COMPARISON_RU.md` — сравнение полного SLE-замысла, TFW и существующих решений.
- `docs/SVE_TFW_INTEGRATION_v1.md` — API, состояние, власть и восстановление.
- `docs/CONFIGURATION_v1.md` — новые настройки; остальные параметры раскрыты в трёх YAML и `docs/CONFIGURATION_v0_9.md`.
- `docs/MIGRATION_v1.md` — переход с v0.9, без потери первичных записей.
- `docs/TEST_REPORT_v1.md` — выполненные проверки и непроверенные реальные окружения.

v1 — релиз интеграционной платформы. Большая SLE-архитектура из препринта, автоматический merge/deploy, Wasm/escrow, HA и федерация не объявляются реализованными. Божьей помощи — и проверяемых добрых плодов.
