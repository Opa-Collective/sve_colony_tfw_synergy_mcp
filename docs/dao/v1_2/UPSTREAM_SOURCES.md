# Upstream contracts checked for v0.9

Checked 2026-10-04 using primary documentation/source. Update adapter contracts
when changing pins.

| Source | Pinned release | Commit |
|---|---|---|
| [Paperclip](https://github.com/paperclipai/paperclip) | v2026.1001.0 | 8f8a0ab7effbd6a0584107d8038736c134ee5047 |
| [NousResearch Hermes](https://github.com/NousResearch/hermes-agent) | v2026.9.24 | f97608f178d1ffeca59860195ab7da295f7c8e5f |

Paperclip uses Docker production target, whole persistent /paperclip,
authenticated/private deployment and exact callback origin allowlist. Hermes uses
upstream Dockerfile, persistent /opt/data, API key and custom provider. Vendor/up
fetches and verifies sources; upstream trees are not included in the seed ZIP.

Primary references:

- [Paperclip HTTP adapter](https://docs.paperclip.ing/reference/adapters/http/)
- [Issues/checkout](https://docs.paperclip.ing/reference/api/issues/)
- [Agents/keys](https://docs.paperclip.ing/reference/api/agents/)
- [Costs](https://docs.paperclip.ing/reference/api/costs/)
- [Deployment environment](https://docs.paperclip.ing/reference/deploy/environment-variables/)
- [CLI login](https://docs.paperclip.ing/reference/cli/authentication/)
- [Board tokens](https://docs.paperclip.ing/reference/cli/token/)
- [Hermes Docker](https://hermes-agent.nousresearch.com/docs/user-guide/docker)
- [Hermes API server](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server/)
- [LiteLLM Docker](https://docs.litellm.ai/docs/proxy/docker_quick_start)
- [Ollama Docker](https://docs.ollama.com/docker)
- [Ollama macOS](https://docs.ollama.com/macos)
- [Ollama environment/network](https://docs.ollama.com/faq)
- [OpenAI GPT-4.1](https://developers.openai.com/api/docs/models/gpt-4.1)
- [Anthropic Sonnet 4.6](https://platform.claude.com/docs/en/models/sonnet-4-6/overview)
- [DeepSeek API](https://api-docs.deepseek.com/)
- [OpenRouter DeepSeek V3.1](https://openrouter.ai/deepseek/deepseek-chat-v3.1)

Image tags checked: postgres:17-bookworm,
ghcr.io/berriai/litellm:main-v1.81.3-stable, qdrant/qdrant:v1.16.0,
ollama/ollama:0.13.5, rust:1.99-bookworm, python:3.13-slim.
These are tags, not immutable OCI digests. Rust toolchain 1.99.0/Cargo.lock and
PyYAML 6.0.2 are included/pinned. Existence is not a real build/start test.

User deployment references: [Contabo Paperclip](https://contabo.com/en/paperclip-ai-vps-hosting/),
[Contabo Hermes](https://contabo.com/en/hermes-ai-vps-hosting/).
No preinstalled Contabo version/paths/resource guarantees are assumed; inspect
existing instances before attaching them. Costs in YAML are operator coefficients.
