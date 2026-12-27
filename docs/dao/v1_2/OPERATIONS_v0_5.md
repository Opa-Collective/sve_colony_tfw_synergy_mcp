# v0.5 Operations: many servers, many models, one authority path

A physical server may host multiple profiles. Profiles are capabilities, not identities. Prefer at least one core node, several disposable compute workers, one strong local-model node if available, and an off-provider backup/failure domain for serious availability.

Recommended logical profiles:

- `core`: PostgreSQL, NATS, API, immutable artifact authority.
- `knowledge`: Qdrant.
- `intelligence`: Food digestion and local self-debate.
- `local-llm`: Ollama/local model runtime.
- `llm`: LiteLLM gateway to local and paid APIs.
- `agent`: generic cheap/read-only agents.
- `code-agent`: candidate patch builder; canonical repositories are mounted read-only.
- `consortium`: cross-family review/adjudication.
- `janitor`: simplification proposals and body-mass monitoring.
- `worker`: generic Rust task worker.

Use private VPN IPs in Ansible. Provider API credentials should normally exist only on the gateway host. Worker nodes receive the Colony API token and the minimum role-specific capabilities needed.

Do not equate reseller endpoints with independent reviewers. Independence is tracked by base-model/provider family. Local self-debate is useful preprocessing but is one correlated witness.
