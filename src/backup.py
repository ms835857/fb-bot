"""Create an encrypted Dispatch backup. GnuPG prompts for its passphrase."""
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from .instance import DATA_FOLDERS, copy_database, copy_tree, digest, identity
from .dashboard.credentials import Credentials
from .utils import PROJECT_ROOT


def backup(database, output, *, include_secrets=False):
    if not database.is_file():
        raise ValueError("The Dispatch database is unavailable.")
    output = output.resolve()
    if output.exists():
        raise ValueError("Choose a new archive filename.")
    instance, legacy = identity(database)
    with TemporaryDirectory(dir=output.parent) as temporary:
        work = Path(temporary)
        payload = work / "payload"
        payload.mkdir(mode=0o700)
        copy_database(database, payload / "dispatch.sqlite3")
        for name in DATA_FOLDERS:
            source = database.parent / name
            if source.exists():
                target = payload / ("dashboard_data" if name == "instagram-media" else "") / name
                target.parent.mkdir(exist_ok=True)
                copy_tree(source, target)
        for name in ("keep_friends.txt", "keep_groups.txt"):
            if (PROJECT_ROOT / name).is_file():
                copy_tree(PROJECT_ROOT / name, payload / name)
        if include_secrets:
            credentials = Credentials(instance, legacy)
            secrets = payload / "credentials"
            secrets.mkdir(mode=0o700)
            for key in ("ai", "instagram", "facebook-page"):
                value = credentials.read(key)
                if value:
                    (secrets / key).write_text(json.dumps(value), encoding="utf-8")
        files = {str(path.relative_to(payload)): digest(path)
                 for path in sorted(payload.rglob("*")) if path.is_file()}
        (payload / "manifest.json").write_text(json.dumps({
            "schema": 1, "instance_id": instance, "includes_secrets": include_secrets, "sha256": files,
        }, indent=2) + "\n", encoding="utf-8")
        with tarfile.open(work / "payload.tar", "w") as archive:
            for path in sorted(payload.iterdir()):
                archive.add(path, arcname=path.name)
        compressed = work / "payload.tar.zst"
        subprocess.run(["zstd", "-q", str(work / "payload.tar"), "-o", str(compressed)], check=True)
        encrypted = work / "encrypted"
        subprocess.run(["gpg", "--symmetric", "--cipher-algo", "AES256", "--output",
                        str(encrypted), str(compressed)], check=True)
        encrypted.chmod(0o600)
        # Publish atomically without replacing an existing backup.
        output.hardlink_to(encrypted)
    return output


def restore(archive, destination):
    """Decrypt into a new directory and verify before exposing restored data."""
    archive = archive.resolve(strict=True)
    destination = destination.resolve()
    if destination.exists():
        raise ValueError("Choose a new restore directory.")
    with TemporaryDirectory(dir=destination.parent) as temporary:
        work = Path(temporary)
        compressed = work / "payload.tar.zst"
        subprocess.run(["gpg", "--output", str(compressed), "--decrypt", str(archive)], check=True)
        tar_path = work / "payload.tar"
        subprocess.run(["zstd", "-dq", str(compressed), "-o", str(tar_path)], check=True)
        output = work / "restored"
        output.mkdir(mode=0o700)
        with tarfile.open(tar_path) as bundle:
            if any(not (member.isfile() or member.isdir()) for member in bundle.getmembers()):
                raise ValueError("The archive contains unsupported entries.")
            bundle.extractall(output, filter="data")
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        actual = {str(path.relative_to(output)): digest(path)
                  for path in output.rglob("*") if path.is_file() and path != output / "manifest.json"}
        if manifest.get("schema") != 1 or manifest.get("sha256") != actual or "dispatch.sqlite3" not in actual:
            raise ValueError("The archive failed its manifest check.")
        media = output / "dashboard_data" / "instagram-media"
        if media.is_dir():
            media.rename(output / "instagram-media")
        output.rename(destination)
    return destination / "dispatch.sqlite3"
