ALTER TABLE settings ADD COLUMN automation_master INTEGER NOT NULL DEFAULT 0 CHECK(automation_master IN (0,1));
ALTER TABLE drafts ADD COLUMN approval_state TEXT NOT NULL DEFAULT 'DRAFT' CHECK(approval_state IN ('DRAFT','PENDING_APPROVAL','APPROVED','REVOKED'));
ALTER TABLE drafts ADD COLUMN approved_at TEXT;
ALTER TABLE drafts ADD COLUMN approved_by TEXT;
ALTER TABLE drafts ADD COLUMN approved_payload_hash TEXT;
CREATE TRIGGER invalidate_drafts AFTER UPDATE OF body,destination,page_id ON drafts BEGIN UPDATE drafts SET approval_state='DRAFT',approved_at=NULL,approved_by=NULL,approved_payload_hash=NULL WHERE id=NEW.id; END;
CREATE TRIGGER reopen_drafts AFTER UPDATE OF status ON drafts WHEN NEW.status='review' BEGIN UPDATE drafts SET approval_state='DRAFT',approved_at=NULL,approved_by=NULL,approved_payload_hash=NULL WHERE id=NEW.id; END;
UPDATE drafts SET status='review' WHERE status='approved';
ALTER TABLE ig_posts ADD COLUMN approval_state TEXT NOT NULL DEFAULT 'DRAFT' CHECK(approval_state IN ('DRAFT','PENDING_APPROVAL','APPROVED','REVOKED'));
ALTER TABLE ig_posts ADD COLUMN approved_at TEXT;
ALTER TABLE ig_posts ADD COLUMN approved_by TEXT;
ALTER TABLE ig_posts ADD COLUMN approved_payload_hash TEXT;
CREATE TRIGGER invalidate_ig_posts AFTER UPDATE OF caption,media,audio_id,audio_volume,delivery ON ig_posts BEGIN UPDATE ig_posts SET approval_state='DRAFT',approved_at=NULL,approved_by=NULL,approved_payload_hash=NULL WHERE id=NEW.id; END;
CREATE TRIGGER reopen_ig_posts AFTER UPDATE OF state ON ig_posts WHEN NEW.state='draft' BEGIN UPDATE ig_posts SET approval_state='DRAFT',approved_at=NULL,approved_by=NULL,approved_payload_hash=NULL WHERE id=NEW.id; END;
UPDATE ig_posts SET state='draft' WHERE state='approved';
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
ALTER TABLE jobs RENAME TO jobs_before_gate;
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY,
 kind TEXT NOT NULL,
 payload_json TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','claimed','executing','done','missed','cancelled','needs_review','failed','paused_by_operator')),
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
INSERT INTO jobs SELECT * FROM jobs_before_gate;
DROP TABLE jobs_before_gate;
CREATE INDEX idx_jobs_claim ON jobs(state,next_run_at);
