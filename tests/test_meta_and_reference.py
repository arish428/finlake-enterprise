from datetime import date, datetime, timezone

import pytest

from finlake.generate.reference import eur_rate
from finlake.meta import assert_identifier, incremental_query
from finlake.quality.hashing import canon, record_hash


def test_watermark_query_is_parameterised_by_us_and_rejects_identifiers():
    sql = incremental_query(
        "customers",
        "updated_at",
        datetime(2025, 6, 30, 16, 0, tzinfo=timezone.utc),
    )
    assert "public.customers" in sql
    assert "updated_at >= TIMESTAMPTZ '2025-06-30 16:00:00+00'" in sql
    with pytest.raises(ValueError):
        incremental_query("customers;drop", "updated_at", datetime(2025, 1, 1, tzinfo=timezone.utc))


def test_hash_strips_strings_and_treats_null_as_empty():
    assert canon(None) == ""
    assert canon(" FR ") == "FR"
    left = record_hash({"city": " Paris ", "segment": None}, ("city", "segment"))
    right = record_hash({"city": "Paris", "segment": ""}, ("city", "segment"))
    assert left == right


def test_euro_rate_is_identity_and_other_currencies_stay_positive():
    day = date(2025, 1, 15)
    assert eur_rate("EUR", day) == 1.0
    assert eur_rate("USD", day) > 0
    assert eur_rate("GBP", day) > 0
    assert eur_rate("CHF", day) > 0
