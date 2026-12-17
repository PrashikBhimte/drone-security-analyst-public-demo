CREATE TABLE IF NOT EXISTS runs (
  run_id text PRIMARY KEY, owner_id text NOT NULL, status text NOT NULL CHECK (status IN ('processing','completed','failed')),
  source_type text NOT NULL, source_name text NOT NULL, source_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  rule_version text NOT NULL, config_version text NOT NULL, model_version text,
  created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz, error text,
  result jsonb
);
CREATE INDEX IF NOT EXISTS runs_owner_created ON runs(owner_id, created_at DESC);
CREATE TABLE IF NOT EXISTS frames (
  run_id text NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, frame_id text NOT NULL,
  timestamp_s bigint NOT NULL, source text NOT NULL, visibility text NOT NULL,
  description text NOT NULL, image_path text, telemetry jsonb NOT NULL,
  telemetry_status text NOT NULL, evidence_ref text NOT NULL,
  PRIMARY KEY(run_id, frame_id), UNIQUE(run_id, evidence_ref)
);
CREATE INDEX IF NOT EXISTS frames_run_time ON frames(run_id, timestamp_s);
CREATE INDEX IF NOT EXISTS frames_location ON frames(run_id, (telemetry->>'location'));
CREATE TABLE IF NOT EXISTS observations (
  run_id text NOT NULL, frame_id text NOT NULL, ordinal integer NOT NULL,
  object_type text NOT NULL, zone text NOT NULL, activity text NOT NULL,
  entity_hint text, association_status text NOT NULL, bbox jsonb, confidence double precision,
  PRIMARY KEY(run_id, frame_id, ordinal),
  FOREIGN KEY(run_id, frame_id) REFERENCES frames(run_id, frame_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS observations_object ON observations(run_id, object_type);
CREATE INDEX IF NOT EXISTS observations_zone ON observations(run_id, zone);
CREATE TABLE IF NOT EXISTS entities (
  run_id text NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, entity_key text NOT NULL,
  object_type text NOT NULL, identity_certain boolean NOT NULL, visit_count integer NOT NULL,
  state text NOT NULL, active boolean NOT NULL, last_frame text NOT NULL,
  PRIMARY KEY(run_id, entity_key), FOREIGN KEY(run_id, last_frame) REFERENCES frames(run_id, frame_id)
);
CREATE TABLE IF NOT EXISTS events (
  run_id text NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, ordinal integer NOT NULL,
  event_type text NOT NULL, entity_key text NOT NULL, zone text NOT NULL,
  visit_no integer NOT NULL, timestamp_s bigint NOT NULL, evidence_status text NOT NULL,
  payload jsonb NOT NULL, PRIMARY KEY(run_id, ordinal),
  FOREIGN KEY(run_id, entity_key) REFERENCES entities(run_id, entity_key)
);
CREATE INDEX IF NOT EXISTS events_time ON events(run_id, timestamp_s);
CREATE TABLE IF NOT EXISTS alerts (
  run_id text NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, ordinal integer NOT NULL,
  rule_id text NOT NULL, rule_version text NOT NULL, severity text NOT NULL,
  timestamp_s bigint NOT NULL, evidence_status text NOT NULL, payload jsonb NOT NULL,
  PRIMARY KEY(run_id, ordinal)
);
CREATE INDEX IF NOT EXISTS alerts_time ON alerts(run_id, timestamp_s);
CREATE TABLE IF NOT EXISTS evidence_refs (
  run_id text NOT NULL, kind text NOT NULL, item_ordinal integer NOT NULL,
  frame_id text NOT NULL, evidence_ref text NOT NULL,
  PRIMARY KEY(run_id, kind, item_ordinal, frame_id),
  FOREIGN KEY(run_id, frame_id) REFERENCES frames(run_id, frame_id) ON DELETE CASCADE
);
-- No public Data API policies: the backend connects through PostgreSQL only.
ALTER TABLE runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE frames ENABLE ROW LEVEL SECURITY;
ALTER TABLE observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_refs ENABLE ROW LEVEL SECURITY;
