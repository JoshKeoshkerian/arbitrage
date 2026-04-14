"""ID generation helpers."""

from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    """Return deterministic-looking prefixed unique id."""

    return f"{prefix}_{uuid.uuid4().hex[:12]}"
