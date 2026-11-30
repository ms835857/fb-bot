"""Render and install the Dispatch systemd user unit without starting it."""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def quote(path):
    value = str(path)
    if any(ord(character) < 32 for character in value):
        raise ValueError("The project path contains a control character.")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a unit for inspection without installing it.")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    unit = (project / "deploy/dispatch.service").read_text()
    python = project / ".venv/bin/python"
    if not python.is_file():
        python = Path(sys.executable)
    quote(project)  # Validate the path before interpolating WorkingDirectory.
    unit = unit.replace("@PROJECT@", str(project).replace("%", "%%")).replace("@PYTHON@", quote(python))
    if args.output:
        target = args.output
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        target = config / "systemd/user/dispatch.service"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(unit)
    if not args.output:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    print(target)


if __name__ == "__main__":
    main()
