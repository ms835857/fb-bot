"""Private local credential files, isolated by dashboard database."""

import json
import logging
import os
import re
import stat
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


class Credentials:
    def __init__(self, instance, legacy=None):
        state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.directory = state / "dispatch-desktop" / instance
        self.legacy = (state / "dispatch-desktop" / legacy
                       if legacy and re.fullmatch(r"[a-f0-9]{64}", legacy) else None)

    def read(self, name):
        return self._read(self.directory, name) or (self._read(self.legacy, name) if self.legacy else {})

    def _read(self, directory, name):
        try:
            with open(directory / name, "r", encoding="utf-8", opener=self._open) as file:
                info = os.fstat(file.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError("Unsafe credential file permissions")
                value = json.load(file)
                if not isinstance(value, dict) or not all(isinstance(item, str) for item in value.values()):
                    raise ValueError("Invalid credential file")
                return value
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logging.getLogger(__name__).warning("Could not load saved %s credentials.", name)
            return {}

    @staticmethod
    def _open(path, flags):
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    def save(self, name, value):
        temporary = None
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = self.directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise OSError("Unsafe credential directory permissions")
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as file:
                temporary = Path(file.name)
                json.dump(value, file)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.directory / name)
            temporary = None
        except OSError:
            raise ValueError("Dispatch Desktop could not save the credential in your private local settings.") from None
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)
