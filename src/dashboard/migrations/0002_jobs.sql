CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY,
 kind TEXT NOT NULL,
 payload_json TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','claimed','executing','done','missed','cancelled','needs_review','failed')),
 attempts INTEGER NOT NULL DEFAULT 0,
 max_attempts INTEGER NOT NULL DEFAULT 3,
 next_run_at REAL NOT NULL,
 lease_until REAL,
 fence TEXT,
 idempotency_key TEXT NOT NULL UNIQUE,
 last_error TEXT,
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs(state,next_run_at);
