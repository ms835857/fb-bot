"""Read-only Command Deck metrics for the local scheduler."""

from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic, process_time, time
from uuid import uuid4
from zoneinfo import ZoneInfo

from .instagram import daily_slot
PROCESS_INSTANCE = uuid4().hex


def snapshot(app, lifecycle):
    next_slot = None
    if app.instagram.awake and app.instagram.token:
        with app.connect() as db:
            settings = db.execute("SELECT * FROM ig_settings").fetchone()
            approved = db.execute("SELECT 1 FROM ig_posts WHERE state='approved' AND delivery='api' LIMIT 1").fetchone()
        if approved:
            zone = ZoneInfo(settings["timezone"])
            now = time()
            day = datetime.fromtimestamp(now, zone).date()
            clock = datetime.strptime(settings["post_at"], "%H:%M").time()
            slot = daily_slot(day, clock, zone).timestamp()
            if settings["last_day"] == day.isoformat() or now - slot > 7200:
                slot = daily_slot(day + timedelta(days=1), clock, zone).timestamp()
            next_slot = slot

    memory = None
    try:
        status = Path("/proc/self/status").read_text().splitlines()
        memory = next(int(line.split()[1]) for line in status if line.startswith("VmRSS:"))
    except (OSError, StopIteration, ValueError):
        pass
    return {**lifecycle.snapshot(), "next_publish": next_slot, "rss_kib": memory,
            "cpu_seconds": process_time(), "sample_seconds": monotonic(),
            "process_instance": PROCESS_INSTANCE,
            "gemini_remaining": None}
