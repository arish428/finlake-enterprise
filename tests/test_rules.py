from finlake.quality.rules import gate_decision, score_rows


def valid_customer(**overrides):
    row = {
        "customer_id": 7,
        "customer_number": "C00000007",
        "customer_segment": "RETAIL",
        "risk_rating": "LOW",
        "kyc_status": "VERIFIED",
        "country_code": "FR",
        "gender": "F",
        "email": "ada@finlake.example",
    }
    row.update(overrides)
    return row


def test_bad_email_is_a_warning_and_stays_in_silver():
    valid, quarantined, scorecard = score_rows("customers", [valid_customer(email="not-an-email")])
    assert quarantined == []
    assert valid[0]["_dq_warnings"] == "email_format"
    email_rule = next(item for item in scorecard if item["rule_name"] == "email_format")
    assert email_rule["severity"] == "warning"
    assert email_rule["failed_rows"] == 1


def test_invalid_country_is_quarantined():
    valid, quarantined, _scorecard = score_rows("customers", [valid_customer(country_code="XX")])
    assert valid == []
    assert quarantined[0]["_violations"] == ["country_accepted"]


def test_zero_amount_transaction_is_quarantined():
    row = {
        "transaction_id": 5,
        "account_id": 1,
        "amount": 0,
        "currency_code": "EUR",
        "transaction_type": "FEE",
        "status": "POSTED",
        "channel": "BATCH",
        "posting_date": "2025-01-01",
    }
    valid, quarantined, _scorecard = score_rows("transactions", [row])
    assert valid == []
    assert "amount_not_zero" in quarantined[0]["_violations"]


def test_gate_allows_a_small_critical_tail_and_stops_a_broken_extract():
    quiet = [{"rule_name": "currency_accepted", "severity": "critical", "failed_rows": 3, "passed_rows": 97}]
    assert gate_decision(100, 97, quiet, 0.25) is None
    assert gate_decision(0, 0, quiet, 0.25) is None
    assert "every row failed" in gate_decision(10, 0, quiet, 0.25)
    broken = [{"rule_name": "currency_accepted", "severity": "critical", "failed_rows": 40, "passed_rows": 60}]
    assert "failure ratio" in gate_decision(100, 60, broken, 0.25)


def test_unknown_entity_is_rejected():
    try:
        score_rows("not_an_entity", [])
    except KeyError as exc:
        assert "not_an_entity" in str(exc)
    else:
        raise AssertionError("expected KeyError")
