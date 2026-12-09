"""Canonical hashing for change detection.

Spark SCD Type 1 hashes with the same separator convention inside the job.
SCD Type 2 uses this function on the driver so the unit-tested code is the
code that decides whether a customer version opens.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Any


def canon(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.replace(tzinfo=None)
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.6f}"
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value).strip()


def record_hash(row: dict, fields: tuple[str, ...] | list[str]) -> str:
    payload = "|".join(canon(row.get(field)) for field in fields)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
