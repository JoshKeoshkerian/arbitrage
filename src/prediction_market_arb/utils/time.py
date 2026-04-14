"""Datetime helpers."""

from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return current UTC-aware datetime."""

    return datetime.now(tz=UTC)
