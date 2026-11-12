-- PostgreSQL 15+ reference DDL; prefer versioned Alembic command below.
-- Fresh installs only; NEVER run against an existing production database.
BEGIN;
CREATE TABLE client_quotas (
  client_id VARCHAR(64) PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE model_quotas (
  model_id VARCHAR(64) PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE jobs (
  id VARCHAR(36) PRIMARY KEY,
  client_id VARCHAR(64) NOT NULL,
  request_id VARCHAR(36) NOT NULL,
  idempotency_key VARCHAR(128),
  fingerprint VARCHAR(64) NOT NULL,
  kind VARCHAR(24) NOT NULL,
  purpose VARCHAR(32) NOT NULL,
  model_requested VARCHAR(256) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'queued',
  prompt_sha256 VARCHAR(64) NOT NULL,
  config_sha256 VARCHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT uq_jobs_client_request UNIQUE (client_id, request_id),
  CONSTRAINT uq_jobs_client_idempotency UNIQUE (client_id, idempotency_key)
);
CREATE INDEX ix_jobs_client_created ON jobs (client_id, created_at);
CREATE TABLE runs (
  id VARCHAR(36) PRIMARY KEY,
  job_id VARCHAR(36) NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  model_id VARCHAR(64) NOT NULL,
  model_revision VARCHAR(128),
  quantization VARCHAR(32) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'queued',
  claim_token VARCHAR(36),
  attempt_count INTEGER NOT NULL DEFAULT 1,
  result_json TEXT,
  metrics_json TEXT,
  config_json TEXT,
  error_code VARCHAR(64),
  modal_call_id VARCHAR(128),
  dispatch_claimed_at TIMESTAMPTZ,
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  CONSTRAINT uq_run_model_attempt UNIQUE (job_id, model_id, attempt_count)
);
CREATE INDEX ix_runs_job_id ON runs (job_id);
CREATE TABLE usage_windows (
  id SERIAL PRIMARY KEY,
  client_id VARCHAR(64) NOT NULL,
  scope VARCHAR(64) NOT NULL,
  bucket_start INTEGER NOT NULL,
  used INTEGER NOT NULL,
  CONSTRAINT uq_usage_window UNIQUE (client_id, scope, bucket_start)
);
COMMIT;
