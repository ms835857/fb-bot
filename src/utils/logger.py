from __future__ import annotations

import logging
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

console = Console()
_LOGGERS: dict[str, logging.Logger] = {}


def get_logger(name: str = "fb_bot") -> logging.Logger:
    if name in _LOGGERS:
        return _LOGGERS[name]

    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    file_handler = logging.FileHandler(log_dir / "fb_profile_setup.log", encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )

    console_handler = RichHandler(console=console, show_time=False, show_path=False)
    console_handler.setFormatter(logging.Formatter("%(message)s"))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    _LOGGERS[name] = logger
    return logger


def warn(message: str) -> None:
    console.print(f"[yellow]WARNING: {message}[/yellow]")


def manual_prompt(message: str) -> None:
    console.print(f"[yellow]{message}[/yellow]")
    try:
        if sys.stdin.isatty():
            input()
        else:
            console.print("[yellow]Non-interactive session: continuing without confirmation.[/yellow]")
    except EOFError:
        pass
