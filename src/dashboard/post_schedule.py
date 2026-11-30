"""Shared Pakistan time formatting and input for planned social posts."""

from datetime import datetime
from zoneinfo import ZoneInfo

PKT = ZoneInfo("Asia/Karachi")


def parse_pkt(value):
    if not isinstance(value, str):
        raise ValueError("Enter the posting time in PKT.")
    if not value.strip():
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=PKT).timestamp()
    except ValueError:
        raise ValueError("Enter the PKT time as YYYY-MM-DD HH:MM.") from None


def pkt_time(timestamp):
    return datetime.fromtimestamp(timestamp, PKT).strftime("%Y-%m-%d %H:%M") if timestamp is not None else ""
