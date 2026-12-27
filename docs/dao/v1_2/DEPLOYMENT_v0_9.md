# Contabo, Mac и Linux: v0.9

## Одна рабочая ячейка

Начальная схема: один Linux VPS содержит PostgreSQL/Rust, одну integration службу
с журналом бюджета, LiteLLM, Paperclip и два Hermes. Ollama может работать на этом
VPS либо на отдельном Mac/Linux. Contabo application image — точка старта; релиз
также собирает закреплённые upstream исходники самостоятельно. Не запускайте второй
Paperclip на уже занятом порту.

Docker Engine, Compose >=2.30, Git и Python >=3.11 установите до `up`.
Сборки требуют GitHub, реестров контейнеров и репозиториев пакетов.
Размер VPS подбирайте по замерам RAM, диска, latency и CPU выбранных моделей.
Default Qwen 8B/32K может оказаться тяжёлым для малого CPU VPS.

По умолчанию порты публикуются на loopback; используйте SSH-туннель из
`START_HERE_RU.md`. Для VPN-доступа измените следующие поля полного YAML:

```yaml
deployment:
  bind_host: 100.64.0.10
colony:
  host_url: http://100.64.0.10:8080
gateway:
  host_url: http://100.64.0.10:8090
paperclip:
  host_url: http://100.64.0.10:3100
  allowed_hostnames: [localhost, paperclip, 100.64.0.10]
```

Это фрагмент изменений, не самостоятельный конфиг. Внутренние Docker URLs остаются
`colony-api`, `integration`, `paperclip` для сервисов на том же сервере.
VPN ACL/firewall ограничьте своими узлами. Public bind требует acknowledge в YAML
и самостоятельного TLS/auth proxy; автоматической публикации в релизе нет.

## VPS без локального inference

Полный YAML: `config/colony.api-only.example.yaml`. Включены DeepSeek, Anthropic и
OpenAI; локальный Ollama/Food выключены. **Preset явно выбирает
`default_data_class: external`: задачи отправляются провайдерам API.** Используйте
его для разрешённого к отправке материала. Можно оставить `private` и разрешать
external отдельно для каждой задачи.

```bash
cp config/colony.api-only.example.yaml config/colony.yaml
./colony.sh init
# Fill DEEPSEEK_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY in .env.
./colony.sh up
./colony.sh doctor --live
```

Остальной запуск/provisioning совпадает со стартовой инструкцией. Стоимость —
коэффициенты бюджета оператора, а не тарифы API. OpenRouter включается отдельно;
reseller одной family не считается новым независимым reviewer. Подписка
ChatGPT/Claude не подставляется вместо API credential.

Default consortium требует три reviewer families помимо family builder. В preset
с тремя облачными families после исключения builder остаётся две: такой quorum
не достигается. Для полного panel добавьте ещё одну независимую модель/family
(например, private Qwen на Mac). Отдельная роль verifier использует одну независимую
family и всегда оставляет принятие человеку; quorum не подделывается.

## Нативный Ollama на Mac M-series / Intel

Полный YAML для VPS с моделью на Mac: `config/colony.mac-inference.example.yaml`.
Замените `100.64.0.20` своим VPN IP. Установите Ollama по
[официальной инструкции](https://docs.ollama.com/macos): текущая документация
указывает macOS 14+, CPU/GPU для M-series и CPU для x86.

Если Ollama запущен приложением macOS:

```bash
launchctl setenv OLLAMA_HOST "100.64.0.20:11434"
launchctl setenv OLLAMA_NO_CLOUD "1"
# Restart the Ollama application, then:
ollama pull qwen3:8b
```

Для CLI сервера после остановки уже работающего приложения:

```bash
OLLAMA_HOST=100.64.0.20:11434 OLLAMA_NO_CLOUD=1 ollama serve
```

Разрешите подключения только от своих узлов в VPN ACL. На VPS:

```bash
cp config/colony.mac-inference.example.yaml config/colony.yaml
./colony.sh init
./colony.sh up
./colony.sh doctor --live
python3 scripts/live_smoke.py
```

`models-pull` управляет Compose Ollama на VPS; для внешнего Mac загружайте модели
на самом Mac. Используется Ollama protocol с явным `num_ctx`; OpenAI compatibility
endpoint сам по себе этот параметр не задаёт. Mac может быть управляющей «головой»:
редактор, Git, UI через туннель, Ansible controller. Playbook управляет Linux, не macOS.
Сон/отключение Mac ведёт к отказу inference и quarantine; private задача
автоматически не уходит в облако.

## Уже установленный Paperclip / Hermes

Для внешнего Paperclip удалите `paperclip` из profiles, оставьте enabled=true,
задайте host/internal URLs до существующего сервера. На нём разрешите **точный
origin** callback через `PAPERCLIP_HTTP_ADAPTER_PRIVATE_ENDPOINT_ALLOWLIST`,
перезапустите Paperclip, затем provision с board token нужной компании.
Проверьте доступ сервера к callback через VPN.

Для внешнего Hermes удалите `hermes` из profiles и задайте instance
`mode: external`, `api_url` и отдельные API/gateway keys. Настройте там:

- API server с обязательным key, private bind/ACL;
- custom provider, base_url `http://VPN-CORE:8090/v1` и inference key из
  соответствующего `*_GATEWAY_KEY`;
- chat completions, explicit model aliases, API platform toolsets;
- max_concurrent_runs=1, max_turns и выключенную память по примеру
  `data/hermes/<instance>/config.yaml` после render.

Не запускайте посторонние чаты на dedicated instances: иначе нельзя отнести
inference к задаче. Копируйте только конфиг/ключи instance, не общий `.env`.
Candidate-file export автоматизирован для managed Hermes; внешний Hermes должен
отдельно выгрузить файлы в SVE artifacts или предоставить проверяемые hashes/пути.

## Следующие Linux-узлы

Сначала вынесите inference: provider API base указывает на private VPN URL другого
Ollama/vLLM/OpenAI-compatible сервера. Для OpenAI-compatible backend используйте
`kind: openai`, его credential/model/context. Это сохраняет центральную бюджетную
книгу и один источник решений.

`deployment.nodes` генерирует Ansible inventory. Замените адреса-заглушки,
настройте отдельный полный YAML для каждого host (`colony_config_local_path` в inventory).
Узел с `[local-llm]` содержит Ollama; `[hermes]` — tool instances. Укажите внешние
VPN URLs там, где Docker service names другого хоста недоступны.
См. `ansible/README.md` для deploy/credentials.

Не копируйте integration state одновременно работающему второму executor.
SQLite бюджет принадлежит одной integration службе: лимиты не являются общим
fleet лимитом независимых integration/SQLite. Отдельной ячейке задайте свой
project name, budgets, company/registry, worker identity и secrets.
При нескольких executors одного core leases обеспечивают владение задачами,
но суммарный бюджет и общий admission controller пока не реализованы.

Старые profiles `agent`, `worker`, `consortium`, `code-agent` сохранены для
совместимости. Не активируйте их для тех же ролей без отдельной маршрутизации:
они не используют task-bound accounting нового worker.

## Эксплуатация

Следите за doctor, health/logs, operations, остатком диска и latency моделей.
Контейнерные логи ротируются. Backup содержит secret material: ограничьте доступ,
скопируйте отдельно от VPS. Offsite flag фиксирует требование, передачи offsite нет.
Qdrant — восстанавливаемый индекс: snapshot/reindex policy планируйте отдельно.
Полное восстановление Paperclip/Hermes проверяйте staged boot на изолированном хосте.
