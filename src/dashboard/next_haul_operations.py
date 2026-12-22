"""Read-only connection monitoring and private recovery copies for NextHaul."""

import re
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..instance import copy_database, digest
from .next_haul_meta import MetaRequestError, verified_page_name

WARNING_WINDOW = 7 * 86400
CHECK_INTERVAL = 6 * 3600
RECHECK_INTERVAL = 300
BACKUP_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}")


class NextHaulOperations:
    def __init__(self, workspace):
        self.workspace = workspace
        self.backups = workspace.root / "backups"
        with workspace.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS facebook_connection_health (
                    id INTEGER PRIMARY KEY CHECK(id=1), credential_verified_at TEXT NOT NULL,
                    version TEXT NOT NULL, checked_at INTEGER NOT NULL, result TEXT NOT NULL
                )
            """)

    @staticmethod
    def _expiry(connection):
        values = [connection.get(field, "") for field in ("expires_at", "data_access_expires_at")]
        if not all(re.fullmatch(r"[0-9]{1,12}", value) and int(value) <= 253402300799 for value in values):
            return None
        return min((int(value) for value in values if int(value)), default=0)

    def health(self):
        connection = self.workspace.publishing.status()
        if not connection:
            return {"status": "missing", "checked_at": None, "expiry": None}
        expires = self._expiry(connection)
        version = self.workspace.meta.status()["version"]
        with self.workspace.connect() as db:
            row = db.execute("""
                SELECT checked_at,result FROM facebook_connection_health
                 WHERE id=1 AND credential_verified_at=? AND version=?
            """, (connection["verified_at"], version)).fetchone()
        now = time.time()
        status = row["result"] if row else "unchecked"
        if expires is None or (expires and expires <= now):
            status = "reauthorize"
        elif status not in ("reauthorize", "restricted") and expires and expires <= now + WARNING_WINDOW:
            status = "expiring"
        return {"status": status, "checked_at": row["checked_at"] if row else None, "expiry": expires,
                "last_result": row["result"] if row else None}

    def check(self, _data=None, *, automatic=False):
        workspace = self.workspace
        with workspace.meta.lock:
            connection = workspace.publishing.status()
            if not connection:
                if automatic:
                    return
                raise ValueError("Save a NextHaul publishing connection first.")
            health = self.health()
            now = int(time.time())
            interval = CHECK_INTERVAL if health["last_result"] != "unavailable" else RECHECK_INTERVAL
            if automatic and (health["status"] in ("reauthorize", "restricted")
                              or (health["checked_at"] is not None and now - health["checked_at"] < interval)):
                return
            page_id = connection["page_id"]
            version = workspace.meta.status()["version"]
            try:
                token = workspace.publishing.token_for(page_id)
            except ValueError:
                result = "reauthorize"
            else:
                try:
                    verified_page_name(version, page_id, token)
                    result = "reachable"
                except MetaRequestError as exc:
                    result = {190: "reauthorize", 10: "restricted", 200: "restricted",
                              283: "restricted"}.get(exc.code, "unavailable")
                except ValueError:
                    result = "unavailable"
            with workspace.connect() as db:
                db.execute("""
                    INSERT INTO facebook_connection_health VALUES(1,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET credential_verified_at=excluded.credential_verified_at,
                        version=excluded.version,checked_at=excluded.checked_at,result=excluded.result
                """, (connection["verified_at"], version, now, result))

    def snapshot(self):
        ids = sorted((path.name for path in self.backups.iterdir()
                      if BACKUP_ID.fullmatch(path.name) and path.is_dir() and not path.is_symlink()),
                     reverse=True) if self.backups.is_dir() else []
        return {"health": self.health(), "latest_backup": ids[0] if ids else None}

    @staticmethod
    def _copy(source_db, source_media, destination):
        database = destination / "next-haul.sqlite3"
        database.touch(mode=0o600, exist_ok=False)
        copy_database(source_db, database)
        media = destination / "media"
        media.mkdir(mode=0o700)
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            assets = db.execute("SELECT id,sha256,bytes FROM assets").fetchall()
        for asset_id, sha256, size in assets:
            if not re.fullmatch(r"[a-f0-9]{32}", asset_id):
                raise ValueError("A backup media record has an invalid name.")
            source = source_media / asset_id
            if source.is_symlink() or not source.is_file():
                raise ValueError("A workspace media file is missing or invalid.")
            target = media / asset_id
            with target.open("xb") as output, source.open("rb") as content:
                shutil.copyfileobj(content, output)
            if target.stat().st_size != size or digest(target) != sha256:
                raise ValueError("A media file does not match its saved version. Backup verification failed.")
        return database

    def backup(self, _data=None):
        from .next_haul import private_directory

        directory = private_directory(self.backups)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_id = stamp + "-" + uuid4().hex[:8]
        with TemporaryDirectory(prefix=".backup-", dir=directory) as scratch:
            staged = private_directory(Path(scratch) / "snapshot")
            try:
                self._copy(self.workspace.path, self.workspace.media, staged)
            except RuntimeError:
                raise ValueError("The NextHaul database backup failed its integrity check.") from None
            staged.rename(directory / backup_id)
        return backup_id

    def rehearse(self, data):
        backup_id = data.get("backup_id")
        if not isinstance(backup_id, str) or not BACKUP_ID.fullmatch(backup_id):
            raise ValueError("Choose a NextHaul backup.")
        from .next_haul import private_directory

        source = self.backups / backup_id
        if not source.is_dir():
            raise ValueError("This NextHaul backup is missing.")
        private_directory(self.backups)
        private_directory(source)
        with TemporaryDirectory(prefix=".restore-check-", dir=self.backups) as scratch:
            try:
                database = self._copy(source / "next-haul.sqlite3", source / "media", Path(scratch))
            except RuntimeError:
                raise ValueError("The NextHaul backup failed its database integrity check.") from None
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("UPDATE settings SET paused=1,dry_run=1 WHERE id=1")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("The restored queue has inconsistent draft or media references.")
                if db.execute("SELECT paused,dry_run FROM settings").fetchone() != (1, 1):
                    raise ValueError("The restored publishing controls could not be verified.")
                db.execute("SELECT COUNT(*) FROM facebook_queue").fetchone()
                db.execute("SELECT COUNT(*) FROM next_haul_pilot_history").fetchone()
