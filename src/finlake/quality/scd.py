"""SCD classification.

Type 2 is applied to customers. The first version is effective from the
source `created_at`, so historical transactions still match. A later change
is effective from the source `updated_at`, which makes a rerun of the same
extract idempotent: the hash and the surrogate key do not move.

Type 1 change detection is the same hash, without a new version.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from finlake.quality.hashing import record_hash

OPEN_END = datetime(2999, 12, 31)


@dataclass(frozen=True)
class Scd2Plan:
    keys_to_close: list[Any]
    close_at: dict[Any, datetime]
    rows_to_insert: list[dict]
    unchanged: int


def _as_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value


def _coerce_ts(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return _as_naive(value).replace(microsecond=0)
    if isinstance(value, str) and value:
        parsed = datetime.fromisoformat(value.replace("Z", ""))
        return _as_naive(parsed).replace(microsecond=0)
    return fallback.replace(microsecond=0)


def classify_scd2(
    existing_rows: list[dict],
    incoming_rows: list[dict],
    business_key: str,
    tracked_fields: tuple[str, ...] | list[str],
    surrogate_column: str,
    as_of: datetime,
) -> Scd2Plan:
    """Compare silver history to one incoming row per business key.

    `existing_rows` may include closed versions. A key that already has
    history but no current row (a crashed run closed it and did not insert)
    is reopened from `updated_at` instead of being treated as a brand-new
    customer effective from `created_at`.
    """
    as_of = _as_naive(as_of).replace(microsecond=0)
    seen: set[Any] = set()
    for row in incoming_rows:
        key = row.get(business_key)
        if key is None:
            raise ValueError(f"Incoming SCD2 row is missing {business_key}")
        if key in seen:
            raise ValueError(f"Duplicate incoming business key {key}")
        seen.add(key)

    known_keys = {row.get(business_key) for row in existing_rows}
    current_by_key: dict[Any, dict] = {}
    for row in existing_rows:
        if not row.get("is_current", True):
            continue
        key = row.get(business_key)
        if key in current_by_key:
            raise ValueError(f"More than one current version for {key}")
        current_by_key[key] = row

    keys_to_close: list[Any] = []
    close_at: dict[Any, datetime] = {}
    rows_to_insert: list[dict] = []
    unchanged = 0

    for incoming in incoming_rows:
        key = incoming[business_key]
        incoming_hash = record_hash(incoming, tracked_fields)
        current = current_by_key.get(key)
        if current is not None and current.get("record_hash") == incoming_hash:
            unchanged += 1
            continue
        if current is None and key not in known_keys:
            # Start of the onboarding day so same-day transactions match this version.
            created = _coerce_ts(incoming.get("created_at"), as_of)
            effective_from = created.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            effective_from = _coerce_ts(incoming.get("updated_at"), as_of)
            if current is not None:
                keys_to_close.append(key)
                close_at[key] = effective_from
        version = dict(incoming)
        version["record_hash"] = incoming_hash
        version["effective_from"] = effective_from
        version["effective_to"] = OPEN_END
        version["is_current"] = True
        version[surrogate_column] = _surrogate(key, effective_from)
        rows_to_insert.append(version)

    return Scd2Plan(
        keys_to_close=keys_to_close,
        close_at=close_at,
        rows_to_insert=rows_to_insert,
        unchanged=unchanged,
    )


def _surrogate(key: Any, effective_from: datetime) -> str:
    raw = f"{key}|{effective_from.strftime('%Y-%m-%d %H:%M:%S')}"
    return record_hash({"raw": raw}, ["raw"])


def changed_keys(
    current_rows: list[dict],
    incoming_rows: list[dict],
    business_key: str,
    tracked_fields: tuple[str, ...] | list[str],
) -> set[Any]:
    """Keys whose tracked attributes differ. Used by SCD1 tests."""
    current_by_key = {row[business_key]: row for row in current_rows}
    changed: set[Any] = set()
    for incoming in incoming_rows:
        key = incoming[business_key]
        current = current_by_key.get(key)
        if current is None:
            changed.add(key)
            continue
        if record_hash(current, tracked_fields) != record_hash(incoming, tracked_fields):
            changed.add(key)
    return changed
