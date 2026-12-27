# v0.5 → v0.9 migration

v0.9 is a separate directory. Keep the original v0.5 archive and deployment.
Do not unpack over running data or use `docker compose down -v` for migration.

1. Stop v0.5 writers. Make a verified PostgreSQL dump and artifact-volume backup;
   preserve Food originals and project-specific configurations.
2. Unpack v0.9 beside v0.5. Port settings into the complete `config/colony.yaml`:
   private binds/URLs, Compose project identity, routes, budgets, gates and paths.
3. Preserve v0.5 POSTGRES_PASSWORD and COLONY_API_TOKEN in the new `.env`, plus
   concrete provider/S3 variables. `init` preserves non-placeholder values and
   creates separate human/integration/gateway/Hermes keys. Never reuse a shared
   key across these domains. Resolve old shell expressions into concrete values.
4. Keep the same deployment.name / Compose project name to reuse named volumes
   on the same host. Verify old volume names with `docker volume ls`; previous
   alternative `-p` values require explicit migration. PostgreSQL remains major 17.
   Unused NATS is removed from the stack; its old volume is not deleted.
5. Copy custom gates.yaml, maintenance.yaml, projects.yaml and project sources.
   Generated model/LiteLLM/consortium/Food settings now come from the main YAML.
   Default gate examples are not scientific project evidence.
6. Validate/start and inspect health. Complete Paperclip login/provisioning, pull
   models, run live smoke and a candidate workflow on staging before operational use.

The original three SQL migrations are byte-identical to v0.5. Migration 0004 adds
queue/lease indexes; there is no destructive schema rewrite in this release.

Behavior changes:

- Approvals use a distinct human token and refuse absent/failed required gates.
- Upload real logs with evidence-submit; model votes do not supply hard evidence.
- API health fails when PostgreSQL is unavailable. Completion checks live leases.
- Interrupted Hermes/tool attempts quarantine instead of rerunning tools blindly.
- Private is the default; enabling API keys alone does not authorize disclosure.
- Default execution uses integration; legacy executors are optional.
- Automatic child-task generation is off; submit explicit Goals/issues.

## Rollback

Keep both archives and pre-migration backups. Stop v0.9 writers first. Prefer
restoring the complete pre-migration DB/artifacts into a separate project/volume
set with the matching v0.5 binary. Additive indexes do not guarantee old token/
approval behavior matches the new policy. Never run both APIs on one writable DB.

Paperclip's embedded DB lives in data/paperclip; Hermes homes in data/hermes;
accounting/jobs under deployment.state_dir. If v0.9 has accepted work, retain that
state and its negative/evidence records before rollback. Do not erase audit history.
