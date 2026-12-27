CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS events (
  event_no BIGSERIAL UNIQUE NOT NULL,
  id UUID PRIMARY KEY,
  stream TEXT NOT NULL,
  kind TEXT NOT NULL,
  actor TEXT NOT NULL,
  correlation_id UUID,
  causation_id UUID,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS artifacts (
  sha256 TEXT PRIMARY KEY CHECK (length(sha256)=64),
  size_bytes BIGINT NOT NULL CHECK (size_bytes>=0),
  path TEXT NOT NULL,
  media_type TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS food_sources (
  id UUID PRIMARY KEY,
  name TEXT NOT NULL,
  media_type TEXT NOT NULL,
  origin TEXT NOT NULL,
  artifact_sha TEXT NOT NULL,
  tags TEXT[] NOT NULL DEFAULT '{}',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS food_sources_sha_idx ON food_sources(artifact_sha);

CREATE TABLE IF NOT EXISTS claims (
  id UUID PRIMARY KEY,
  claim_type TEXT NOT NULL,
  statement TEXT NOT NULL,
  source_refs TEXT[] NOT NULL DEFAULT '{}',
  tags TEXT[] NOT NULL DEFAULT '{}',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS claim_relations (
  id UUID PRIMARY KEY,
  from_claim UUID NOT NULL REFERENCES claims(id),
  to_claim UUID NOT NULL REFERENCES claims(id),
  relation TEXT NOT NULL,
  rationale TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(from_claim,to_claim,relation)
);

CREATE TABLE IF NOT EXISTS tasks (
  id UUID PRIMARY KEY,
  kind TEXT NOT NULL,
  role TEXT NOT NULL,
  objective TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','leased','completed','quarantined','needs_human','cancelled')),
  priority INTEGER NOT NULL DEFAULT 0,
  complexity TEXT NOT NULL,
  risk TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  result JSONB NOT NULL DEFAULT '{}'::jsonb,
  max_cost_usd DOUBLE PRECISION,
  leased_by TEXT,
  lease_expires_at TIMESTAMPTZ,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS tasks_queue_idx ON tasks(status,priority DESC,created_at);

CREATE TABLE IF NOT EXISTS runs (
  id UUID PRIMARY KEY,
  task_id UUID REFERENCES tasks(id),
  git_commit TEXT,
  image_digest TEXT,
  input_manifest_sha TEXT,
  environment JSONB NOT NULL DEFAULT '{}'::jsonb,
  parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
  outputs JSONB NOT NULL DEFAULT '{}'::jsonb,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS metric_samples (
  run_id UUID NOT NULL REFERENCES runs(id),
  metric_name TEXT NOT NULL,
  sample_index INTEGER NOT NULL,
  value DOUBLE PRECISION NOT NULL,
  unit TEXT,
  PRIMARY KEY(run_id,metric_name,sample_index)
);

CREATE TABLE IF NOT EXISTS certificates (
  id UUID PRIMARY KEY,
  subject_kind TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  evidence_refs TEXT[] NOT NULL DEFAULT '{}',
  gates JSONB NOT NULL DEFAULT '{}'::jsonb,
  issuer TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('accept','quarantine','reject','needs_human')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION deny_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'append-only table: % cannot be %', TG_TABLE_NAME, TG_OP;
END $$;

DROP TRIGGER IF EXISTS events_append_only ON events;
CREATE TRIGGER events_append_only BEFORE UPDATE OR DELETE ON events FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS artifacts_append_only ON artifacts;
CREATE TRIGGER artifacts_append_only BEFORE UPDATE OR DELETE ON artifacts FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS claims_append_only ON claims;
CREATE TRIGGER claims_append_only BEFORE UPDATE OR DELETE ON claims FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS claim_relations_append_only ON claim_relations;
CREATE TRIGGER claim_relations_append_only BEFORE UPDATE OR DELETE ON claim_relations FOR EACH ROW EXECUTE FUNCTION deny_mutation();
