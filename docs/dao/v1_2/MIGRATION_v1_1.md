# Migration v1.1

1. Quiesce old integration and back up source/state/secrets. Preserve interrupted traces; deleting them does not authorize replay.
2. Unpack separately; start with a complete v1.1 preset and carry actual provider/topology/credential settings. Add materials/wasm/sle/effects and wasm-executor. Do not just relabel an old config version.
3. PostgreSQL migrations 0001–0003 remain unchanged. New SQLite tables/index are additive. Old approved plans retain the old config digest: export/preserve them and create successor traces with predecessor refs; they do not silently authorize v1.1 work.
4. Run runtime-install/test/init/validate/render and staged boot. Preserve an existing signing seed and cell public identity. Init generates a seed only when absent; mismatches fail.
5. Run live_acceptance_v11.py with Contabo runtime gates, inspect actual evidence, review/accept. Test receiving idempotency separately before connector enablement.

No automatic migration of native TFW Git authority, arbitrary app traffic or old external-effect rights. Original TFW remains unchanged, its native Assisted/Full paths independent. Older docs are historical; current entry points are README/START_HERE_RU.
