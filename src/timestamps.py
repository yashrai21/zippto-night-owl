"""Pure-Python reference implementation of the timestamp rules.

The pipeline does the conversion in SQL (sql/02_cleaning.sql). This module re-implements the
same rule independently so tests can cross-check the SQL row by row.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from src.config import IST_OFFSET_MINUTES, LAUNCH_TS_IST, NIGHT_END_HOUR, NIGHT_START_HOUR

UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
IST_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
LAUNCH = datetime.fromisoformat(LAUNCH_TS_IST)


def is_utc(raw: str) -> bool:
    return bool(UTC_RE.match(raw))


def to_ist(raw: str) -> datetime:
    """'2026-08-24T13:17:47Z' -> 2026-08-24 18:47:47 (IST, naive); naive strings are already IST."""
    if UTC_RE.match(raw):
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ") + timedelta(minutes=IST_OFFSET_MINUTES)
    if IST_RE.match(raw):
        return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    raise ValueError(f"Unrecognised timestamp format: {raw!r}")


def is_night(ts_ist: datetime) -> bool:
    """Half-open window [00:00, 04:00) IST."""
    return NIGHT_START_HOUR <= ts_ist.hour < NIGHT_END_HOUR


def is_since_launch(ts_ist: datetime) -> bool:
    return ts_ist >= LAUNCH
