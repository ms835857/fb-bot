CREATE TABLE publication_attempts (
    attempt_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, platform TEXT NOT NULL,
    post_record_id TEXT NOT NULL, approved_payload_hash TEXT NOT NULL,
    preflight_passed_at TEXT, container_id TEXT, publish_requested_at TEXT,
    published_media_id TEXT, actual_published_at TEXT, status TEXT NOT NULL,
    evidence_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX publication_attempt_post ON publication_attempts(platform,post_record_id,created_at);
