"""Load trusted, locally installed publisher adapters from configuration."""
from importlib import import_module
from pathlib import Path

import yaml

from ..utils import PROJECT_ROOT


def publishers(dashboard, config: Path | None = None):
    path = config or PROJECT_ROOT / "config" / "providers.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["publishers"]
    adapters = {}
    for name, entry in entries.items():
        module_name, class_name = entry.split(":", 1)
        adapters[name] = getattr(import_module(module_name), class_name)(dashboard)
    return adapters
