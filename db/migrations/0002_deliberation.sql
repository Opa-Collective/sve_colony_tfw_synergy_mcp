CREATE TABLE IF NOT EXISTS human_decisions (
  id UUID PRIMARY KEY,
  task_id UUID NOT NULL REFERENCES tasks(id),
  actor TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('approve','quarantine','reject')),
  rationale TEXT,
  packet JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS human_decisions_task_idx ON human_decisions(task_id, created_at DESC);

CREATE TABLE IF NOT EXISTS model_reviews (
  id UUID PRIMARY KEY,
  task_id UUID NOT NULL REFERENCES tasks(id),
  reviewer_alias TEXT NOT NULL,
  provider_family TEXT NOT NULL,
  recommendation TEXT NOT NULL CHECK(recommendation IN ('accept','quarantine','reject','needs_more_evidence')),
  confidence DOUBLE PRECISION CHECK(confidence >= 0 AND confidence <= 1),
  review JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS model_reviews_task_idx ON model_reviews(task_id, created_at);

CREATE TABLE IF NOT EXISTS adjudications (
  id UUID PRIMARY KEY,
  task_id UUID NOT NULL REFERENCES tasks(id),
  adjudicator_alias TEXT NOT NULL,
  provider_family TEXT NOT NULL,
  recommendation TEXT NOT NULL CHECK(recommendation IN ('accept','quarantine','reject','needs_more_evidence')),
  packet JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS adjudications_task_idx ON adjudications(task_id, created_at DESC);

CREATE OR REPLACE FUNCTION deny_deliberation_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'append-only deliberation table: % cannot be %', TG_TABLE_NAME, TG_OP;
END $$;

DROP TRIGGER IF EXISTS human_decisions_append_only ON human_decisions;
CREATE TRIGGER human_decisions_append_only BEFORE UPDATE OR DELETE ON human_decisions FOR EACH ROW EXECUTE FUNCTION deny_deliberation_mutation();
DROP TRIGGER IF EXISTS model_reviews_append_only ON model_reviews;
CREATE TRIGGER model_reviews_append_only BEFORE UPDATE OR DELETE ON model_reviews FOR EACH ROW EXECUTE FUNCTION deny_deliberation_mutation();
DROP TRIGGER IF EXISTS adjudications_append_only ON adjudications;
CREATE TRIGGER adjudications_append_only BEFORE UPDATE OR DELETE ON adjudications FOR EACH ROW EXECUTE FUNCTION deny_deliberation_mutation();
