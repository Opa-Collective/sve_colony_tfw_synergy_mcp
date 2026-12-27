# Agents working in this repository

Follow the colony labor rules in `sve_runtime/labor_rules.md` (the same rules every colony ant gets).

Repository specifics:
- Change sources, YAML templates and the generator (`sve_runtime/render.py`); `runtime/` and root `docker-compose.yml` are generated.
- Verify with `./colony.sh test` and `.venv/bin/python -m pyflakes sve_runtime scripts tools tests`; after source edits regenerate `SHA256SUMS` via `scripts/build_release_v12.py <zip outside the tree>`.
- Secrets live in `.env` (never commit).
- Operator guide: `docs/OPERATOR_RU.md`; ant registry: `config/ants.yaml`.
