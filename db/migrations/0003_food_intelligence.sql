CREATE TABLE IF NOT EXISTS food_chunks (
  id UUID PRIMARY KEY,
  food_id UUID REFERENCES food_sources(id),
  artifact_sha TEXT NOT NULL,
  chunk_index INTEGER NOT NULL,
  locator JSONB NOT NULL DEFAULT '{}'::jsonb,
  text_sha TEXT NOT NULL,
  text TEXT NOT NULL,
  media_type TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(artifact_sha, text_sha, chunk_index)
);
CREATE INDEX IF NOT EXISTS food_chunks_food_idx ON food_chunks(food_id,chunk_index);
CREATE INDEX IF NOT EXISTS food_chunks_text_sha_idx ON food_chunks(text_sha);
CREATE TABLE IF NOT EXISTS food_embeddings (
  id UUID PRIMARY KEY,
  chunk_id UUID NOT NULL REFERENCES food_chunks(id),
  vector_id UUID NOT NULL,
  collection TEXT NOT NULL,
  embedding_model TEXT NOT NULL,
  embedding_backend TEXT NOT NULL,
  dimension INTEGER NOT NULL CHECK(dimension>0),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(chunk_id,collection,embedding_model,embedding_backend)
);
CREATE INDEX IF NOT EXISTS food_embeddings_chunk_idx ON food_embeddings(chunk_id);

ALTER TABLE food_chunks ADD COLUMN IF NOT EXISTS search_tsv tsvector
  GENERATED ALWAYS AS (to_tsvector('simple', coalesce(text,''))) STORED;
CREATE INDEX IF NOT EXISTS food_chunks_search_idx ON food_chunks USING GIN(search_tsv);


CREATE TABLE IF NOT EXISTS food_index_state (
  food_id UUID PRIMARY KEY REFERENCES food_sources(id),
  status TEXT NOT NULL CHECK(status IN ('pending','indexed','no_text','retry')),
  chunk_count INTEGER NOT NULL DEFAULT 0,
  reason TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS digestion_sessions (
  id UUID PRIMARY KEY,
  subject_kind TEXT NOT NULL,
  subject_ref TEXT NOT NULL,
  query TEXT,
  local_model TEXT NOT NULL,
  provider_family TEXT NOT NULL DEFAULT 'local',
  status TEXT NOT NULL CHECK(status IN ('started','completed','quarantined','failed')),
  retrieval JSONB NOT NULL DEFAULT '{}'::jsonb,
  synthesis JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS food_interpretations (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES digestion_sessions(id),
  stage TEXT NOT NULL CHECK(stage IN ('reader','critic','historian','synthesizer','planner')),
  model_alias TEXT NOT NULL,
  provider_family TEXT NOT NULL,
  response JSONB NOT NULL,
  source_refs TEXT[] NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS food_interpretations_session_idx ON food_interpretations(session_id,stage);

CREATE TABLE IF NOT EXISTS food_candidate_relations (
  id UUID PRIMARY KEY,
  from_ref TEXT NOT NULL,
  to_ref TEXT NOT NULL,
  relation TEXT NOT NULL CHECK(relation IN ('exact_duplicate','near_duplicate','supports','contradicts','supersedes','refines','depends_on','implements','falsifies','related')),
  score DOUBLE PRECISION,
  rationale TEXT,
  status TEXT NOT NULL DEFAULT 'proposed' CHECK(status IN ('proposed','verified','rejected')),
  evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(from_ref,to_ref,relation)
);

CREATE TABLE IF NOT EXISTS food_residuals (
  id UUID PRIMARY KEY,
  session_id UUID REFERENCES digestion_sessions(id),
  source_ref TEXT NOT NULL,
  residual_type TEXT NOT NULL,
  description TEXT NOT NULL,
  priority DOUBLE PRECISION,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TRIGGER IF EXISTS food_chunks_append_only ON food_chunks;
CREATE TRIGGER food_chunks_append_only BEFORE UPDATE OR DELETE ON food_chunks FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS food_embeddings_append_only ON food_embeddings;
CREATE TRIGGER food_embeddings_append_only BEFORE UPDATE OR DELETE ON food_embeddings FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS food_interpretations_append_only ON food_interpretations;
CREATE TRIGGER food_interpretations_append_only BEFORE UPDATE OR DELETE ON food_interpretations FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS food_candidate_relations_append_only ON food_candidate_relations;
CREATE TRIGGER food_candidate_relations_append_only BEFORE UPDATE OR DELETE ON food_candidate_relations FOR EACH ROW EXECUTE FUNCTION deny_mutation();
DROP TRIGGER IF EXISTS food_residuals_append_only ON food_residuals;
CREATE TRIGGER food_residuals_append_only BEFORE UPDATE OR DELETE ON food_residuals FOR EACH ROW EXECUTE FUNCTION deny_mutation();

CREATE TABLE IF NOT EXISTS food_evaluations (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES digestion_sessions(id),
  evaluator_kind TEXT NOT NULL DEFAULT 'local-llm-profile',
  profile JSONB NOT NULL,
  status TEXT NOT NULL DEFAULT 'proposed' CHECK(status IN ('proposed','verified','rejected')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS food_evaluations_session_idx ON food_evaluations(session_id);
CREATE INDEX IF NOT EXISTS food_evaluations_profile_idx ON food_evaluations USING GIN(profile);
DROP TRIGGER IF EXISTS food_evaluations_append_only ON food_evaluations;
CREATE TRIGGER food_evaluations_append_only BEFORE UPDATE OR DELETE ON food_evaluations FOR EACH ROW EXECUTE FUNCTION deny_mutation();
