"""Publication history and local dry-run audit records."""
import hashlib
import json
import time


def record(db, *, platform, mode, destination, url, published_at, caption, media=None, attempt=None, source):
    caption_hash = hashlib.sha256(caption.encode()).hexdigest()
    media_hash = hashlib.sha256(media.read_bytes()).hexdigest() if media and media.is_file() else None
    db.execute("""INSERT OR IGNORE INTO post_journal(platform,execution_mode,destination_id,post_url,published_at,
               caption_sha256,media_sha256,attempt_id,source_key) VALUES(?,?,?,?,?,?,?,?,?)""",
               (platform, mode, destination, url, published_at, caption_hash, media_hash, attempt, source))


def dry_run(db, platform, record_id, details):
    db.execute("INSERT INTO dry_run_audit(created_at,platform,record_id,result_json) VALUES(?,?,?,?)",
               (time.time(), platform, str(record_id), json.dumps(details)))
