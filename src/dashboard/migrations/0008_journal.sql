ALTER TABLE settings ADD COLUMN dry_run_mode INTEGER NOT NULL DEFAULT 0 CHECK(dry_run_mode IN (0,1));
CREATE TABLE post_journal (journal_id INTEGER PRIMARY KEY, platform TEXT NOT NULL, execution_mode TEXT NOT NULL, destination_id TEXT, post_url TEXT, published_at REAL, caption_sha256 TEXT NOT NULL, media_sha256 TEXT, attempt_id TEXT, source_key TEXT NOT NULL UNIQUE);
CREATE TRIGGER journal_immutable_update BEFORE UPDATE ON post_journal BEGIN SELECT RAISE(ABORT,'Journal entries are immutable'); END;
CREATE TRIGGER journal_immutable_delete BEFORE DELETE ON post_journal BEGIN SELECT RAISE(ABORT,'Journal entries are immutable'); END;
CREATE TABLE dry_run_audit (id INTEGER PRIMARY KEY, created_at REAL NOT NULL, platform TEXT NOT NULL, record_id TEXT NOT NULL, result_json TEXT NOT NULL);
