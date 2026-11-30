"""Store Dispatch identity with the data and resolve the default instance."""
from contextlib import closing
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

MISSING = "Data drive not mounted — reconnect or restore from backup"


def legacy_id(database):
    return hashlib.sha256(os.fsencode(database.resolve())).hexdigest()


def identity(database):
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO meta VALUES ('instance_id', ?)", (str(uuid4()),))
        db.execute("INSERT OR IGNORE INTO meta VALUES ('legacy_credentials', ?)", (legacy_id(database),))
        return tuple(db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()[0]
                     for key in ("instance_id", "legacy_credentials"))


def copy_database(source, destination):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old:
        with closing(sqlite3.connect(destination)) as new:
            old.backup(new)
            if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("The copied Dispatch database failed its integrity check.")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def copy_tree(source, target):
    if source.is_symlink():
        raise ValueError("Dispatch data contains an unexpected symbolic link.")
    if source.is_dir():
        target.mkdir()
        for child in source.iterdir():
            copy_tree(child, target / child.name)
    elif source.is_file():
        shutil.copyfile(source, target)
        if digest(source) != digest(target):
            raise RuntimeError("Dispatch could not verify the copied file.")
    else:
        raise ValueError("Dispatch data contains an unsupported file type.")


DATA_FOLDERS = ("instagram-media", "render-packs", "publish-kits")


def default_database(legacy):
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dispatch"
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "dispatch"
    config.mkdir(parents=True, exist_ok=True)
    marker = config / "instance_id"
    with (config / "instance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if marker.exists():
            instance = str(UUID(marker.read_text().strip()))
            root = data / instance
            if not root.is_dir() or not (root / "dispatch.sqlite3").is_file():
                raise RuntimeError(MISSING)
            return root / "dispatch.sqlite3"
        if not legacy.parent.parent.is_dir():
            raise RuntimeError(MISSING)

        # Hold the legacy scheduler's lock during the snapshot and switch.
        legacy.parent.mkdir(parents=True, exist_ok=True)
        with legacy.with_suffix(".sqlite3.lock").open("a") as old_lock:
            try:
                fcntl.flock(old_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Stop the legacy Dispatch backend before migrating its data.") from None
            instance, _ = identity(legacy)
            data.mkdir(parents=True, exist_ok=True)
            root = data / instance
            if not root.exists():
                with TemporaryDirectory(dir=data) as temporary:
                    staged = Path(temporary) / instance
                    staged.mkdir()
                    copied = staged / "dispatch.sqlite3"
                    copy_database(legacy, copied)
                    with closing(sqlite3.connect(copied)) as db, db:
                        db.execute("INSERT OR REPLACE INTO meta VALUES ('moved_from', ?)", (str(legacy),))
                    for name in DATA_FOLDERS:
                        if (legacy.parent / name).exists():
                            copy_tree(legacy.parent / name, staged / name)
                    staged.rename(root)
            if not (root / "dispatch.sqlite3").is_file():
                raise RuntimeError(MISSING)
            staged_marker = config / "instance_id.new"
            staged_marker.write_text(instance + "\n")
            staged_marker.replace(marker)
            return root / "dispatch.sqlite3"


def is_default_database(path, legacy):
    if path.resolve() == legacy.resolve():
        return True
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dispatch"
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "dispatch"
    try:
        instance = str(UUID((config / "instance_id").read_text().strip()))
    except (OSError, ValueError):
        return False
    return path.resolve() == (data / instance / "dispatch.sqlite3").resolve()
