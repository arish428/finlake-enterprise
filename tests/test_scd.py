from datetime import datetime

import pytest

from finlake.domain import CUSTOMER_TRACKED_FIELDS
from finlake.quality.hashing import record_hash
from finlake.quality.scd import OPEN_END, classify_scd2, changed_keys


def customer(**overrides):
    row = {
        "customer_id": 1,
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@finlake.example",
        "phone": "+331000000",
        "address_line": "1 Rue de la Paix",
        "city": "Paris",
        "state": "Ile-de-France",
        "postal_code": "75002",
        "country_code": "FR",
        "customer_segment": "RETAIL",
        "risk_rating": "LOW",
        "kyc_status": "VERIFIED",
        "created_at": datetime(2024, 7, 1, 9, 30),
        "updated_at": datetime(2024, 7, 1, 9, 30),
    }
    row.update(overrides)
    return row


def test_first_version_starts_at_midnight_so_same_day_transactions_match():
    plan = classify_scd2(
        [],
        [customer()],
        "customer_id",
        CUSTOMER_TRACKED_FIELDS,
        "customer_sk",
        datetime(2026, 12, 8, 2, 0),
    )
    assert plan.unchanged == 0
    assert plan.keys_to_close == []
    version = plan.rows_to_insert[0]
    assert version["effective_from"] == datetime(2024, 7, 1, 0, 0, 0)
    assert version["effective_to"] == OPEN_END
    assert version["is_current"] is True
    assert version["record_hash"] == record_hash(customer(), CUSTOMER_TRACKED_FIELDS)


def test_updated_at_alone_does_not_open_a_version():
    incoming = customer(updated_at=datetime(2025, 1, 2, 16, 0))
    current_hash = record_hash(incoming, CUSTOMER_TRACKED_FIELDS)
    existing = [customer(is_current=True, record_hash=current_hash)]
    plan = classify_scd2(
        existing,
        [incoming],
        "customer_id",
        CUSTOMER_TRACKED_FIELDS,
        "customer_sk",
        datetime(2025, 1, 2, 18, 0),
    )
    assert plan.unchanged == 1
    assert plan.rows_to_insert == []
    assert plan.keys_to_close == []


def test_segment_change_closes_the_current_version_at_source_updated_at():
    original = customer()
    changed = customer(
        customer_segment="PREMIUM",
        updated_at=datetime(2025, 8, 1, 16, 0),
    )
    existing = [
        customer(
            is_current=True,
            record_hash=record_hash(original, CUSTOMER_TRACKED_FIELDS),
            effective_from=datetime(2024, 7, 1, 0, 0),
        )
    ]
    plan = classify_scd2(
        existing,
        [changed],
        "customer_id",
        CUSTOMER_TRACKED_FIELDS,
        "customer_sk",
        datetime(2025, 8, 2),
    )
    assert plan.keys_to_close == [1]
    assert plan.close_at[1] == datetime(2025, 8, 1, 16, 0)
    assert plan.rows_to_insert[0]["effective_from"] == datetime(2025, 8, 1, 16, 0)
    assert plan.rows_to_insert[0]["customer_segment"] == "PREMIUM"
    assert plan.rows_to_insert[0]["customer_sk"] != record_hash(
        {"raw": "something-else"}, ["raw"]
    )


def test_closed_history_without_a_current_row_reopens_from_updated_at():
    changed = customer(city="Lyon", updated_at=datetime(2025, 9, 1, 16, 0))
    existing = [customer(is_current=False, record_hash="stale", city="Paris")]
    plan = classify_scd2(
        existing,
        [changed],
        "customer_id",
        CUSTOMER_TRACKED_FIELDS,
        "customer_sk",
        datetime(2025, 9, 1, 18, 0),
    )
    assert plan.keys_to_close == []
    assert plan.rows_to_insert[0]["effective_from"] == datetime(2025, 9, 1, 16, 0)
    assert plan.rows_to_insert[0]["is_current"] is True


def test_duplicate_incoming_key_is_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        classify_scd2(
            [],
            [customer(), customer(city="Lyon")],
            "customer_id",
            CUSTOMER_TRACKED_FIELDS,
            "customer_sk",
            datetime(2025, 1, 1),
        )


def test_two_current_versions_are_rejected():
    hashed = record_hash(customer(), CUSTOMER_TRACKED_FIELDS)
    existing = [
        customer(is_current=True, record_hash=hashed),
        customer(is_current=True, record_hash=hashed, city="Lyon"),
    ]
    with pytest.raises(ValueError, match="More than one current"):
        classify_scd2(
            existing,
            [customer(city="Lille", updated_at=datetime(2025, 2, 1))],
            "customer_id",
            CUSTOMER_TRACKED_FIELDS,
            "customer_sk",
            datetime(2025, 2, 1),
        )


def test_scd1_changed_keys_ignore_untouched_rows():
    current = [{"account_id": 10, "status": "ACTIVE", "current_balance": "10.000000"}]
    incoming = [
        {"account_id": 10, "status": "ACTIVE", "current_balance": "10.000000"},
        {"account_id": 11, "status": "DORMANT", "current_balance": "5.000000"},
    ]
    assert changed_keys(current, incoming, "account_id", ("status", "current_balance")) == {11}
