-- Preserve original migration checksums: v0.5 schemas are not rewritten.
CREATE INDEX IF NOT EXISTS tasks_external_queue_idx ON tasks ((payload->>'external_queue'));
CREATE INDEX IF NOT EXISTS tasks_live_lease_idx ON tasks(leased_by, lease_expires_at) WHERE status='leased';
