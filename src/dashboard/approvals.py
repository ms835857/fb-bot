"""Transactional approval records shared by both publishing destinations."""
import hashlib
import json
import sqlite3
from pathlib import Path


def migrate(db):
    db.execute("BEGIN IMMEDIATE")
    db.execute("CREATE TABLE IF NOT EXISTS dispatch_migrations(name TEXT PRIMARY KEY)")
    for name in ("0004_approvals", "0005_attempts", "0006_content_lab", "0007_guided_posts", "0008_journal"):
        apply_migration(db, name)


def apply_migration(db, name):
    if db.execute("SELECT 1 FROM dispatch_migrations WHERE name=?", (name,)).fetchone():
        return
    statement = ""
    for line in (Path(__file__).with_name("migrations") / (name + ".sql")).read_text().splitlines(True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    db.execute("INSERT INTO dispatch_migrations VALUES (?)", (name,))


def payload_hash(row, account=None):
    fields = ([row["body"], row["destination"], row["page_id"]] if account is None else
              [row["caption"], row["media"], row["audio_id"], row["audio_volume"], row["delivery"], account])
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def approve(db, table, key, account=None):
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    db.execute(f"UPDATE {table} SET approval_state='APPROVED', approved_by='owner', "
               "approved_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), approved_payload_hash=? WHERE id=?",
               (payload_hash(row, account), key))


class ApprovalMismatch(ValueError):
    pass


def gate(db, row, account=None, *, require_master=True):
    if require_master and not db.execute("SELECT automation_master FROM settings WHERE id=1").fetchone()[0]:
        raise ValueError("Automation Master is off.")
    if (row["approval_state"] != "APPROVED" or not row["approved_at"] or not row["approved_by"]
            or payload_hash(row, account) != row["approved_payload_hash"]):
        raise ApprovalMismatch("APPROVAL_HASH_MISMATCH")
