"""Declarative quality checks.

A check fails closed: a null in an accepted-values column is a failure of
that rule as well as of the not-null rule when both are declared. Critical
failures are quarantined. Warnings stay on the silver row and are scored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from finlake.domain import (
    ACCOUNT_STATUSES,
    CARD_STATUSES,
    CARD_TYPES,
    CHANNELS,
    COUNTRY_CODES,
    CURRENCIES,
    CUSTOMER_SEGMENTS,
    GENDERS,
    KYC_STATUSES,
    LOAN_STATUSES,
    PRODUCT_FAMILIES,
    RISK_RATINGS,
    TRANSACTION_STATUSES,
    TRANSACTION_TYPES,
)


@dataclass(frozen=True)
class Check:
    name: str
    severity: str  # critical | warning
    kind: str
    column: str
    argument: Any = None

    def __post_init__(self) -> None:
        if self.severity not in {"critical", "warning"}:
            raise ValueError(f"Unknown severity on {self.name}")


def _present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and value.strip() == "":
        return False
    return True


def is_violation(check: Check, row: dict) -> bool:
    """Return True when the row breaks the check."""
    value = row.get(check.column)
    kind = check.kind
    if kind == "not_null":
        return not _present(value)
    if kind == "in_set":
        if not _present(value):
            return True
        return str(value).strip() not in set(check.argument)
    if kind == "regex":
        if not _present(value):
            return True
        return re.fullmatch(check.argument, str(value).strip()) is None
    if kind == "gt":
        if value is None:
            return True
        return not float(value) > float(check.argument)
    if kind == "ge":
        if value is None:
            return True
        return not float(value) >= float(check.argument)
    if kind == "ne":
        if value is None:
            return True
        return float(value) == float(check.argument)
    if kind == "between":
        if value is None:
            return True
        low, high = check.argument
        number = float(value)
        return not (float(low) <= number <= float(high))
    raise ValueError(f"Unknown check kind {kind}")


def violations(checks: tuple[Check, ...], row: dict) -> list[str]:
    return [check.name for check in checks if is_violation(check, row)]


def critical_violations(checks: tuple[Check, ...], names: list[str]) -> list[str]:
    critical = {check.name for check in checks if check.severity == "critical"}
    return [name for name in names if name in critical]


def warning_violations(checks: tuple[Check, ...], names: list[str]) -> list[str]:
    warnings = {check.name for check in checks if check.severity == "warning"}
    return [name for name in names if name in warnings]


def should_quarantine(checks: tuple[Check, ...], names: list[str]) -> bool:
    return bool(critical_violations(checks, names))


CUSTOMER_CHECKS: tuple[Check, ...] = (
    Check("customer_id_not_null", "critical", "not_null", "customer_id"),
    Check("customer_number_not_null", "critical", "not_null", "customer_number"),
    Check("segment_accepted", "critical", "in_set", "customer_segment", CUSTOMER_SEGMENTS),
    Check("risk_rating_accepted", "critical", "in_set", "risk_rating", RISK_RATINGS),
    Check("kyc_status_accepted", "critical", "in_set", "kyc_status", KYC_STATUSES),
    Check("country_accepted", "critical", "in_set", "country_code", COUNTRY_CODES),
    Check("gender_accepted", "warning", "in_set", "gender", GENDERS),
    Check("email_format", "warning", "regex", "email", r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
)

ACCOUNT_CHECKS: tuple[Check, ...] = (
    Check("account_id_not_null", "critical", "not_null", "account_id"),
    Check("customer_id_not_null", "critical", "not_null", "customer_id"),
    Check("product_id_not_null", "critical", "not_null", "product_id"),
    Check("branch_id_not_null", "critical", "not_null", "branch_id"),
    Check("currency_accepted", "critical", "in_set", "currency_code", CURRENCIES),
    Check("status_accepted", "critical", "in_set", "status", ACCOUNT_STATUSES),
)

TRANSACTION_CHECKS: tuple[Check, ...] = (
    Check("transaction_id_not_null", "critical", "not_null", "transaction_id"),
    Check("account_id_not_null", "critical", "not_null", "account_id"),
    Check("amount_not_null", "critical", "not_null", "amount"),
    Check("amount_not_zero", "critical", "ne", "amount", 0),
    Check("currency_accepted", "critical", "in_set", "currency_code", CURRENCIES),
    Check("type_accepted", "critical", "in_set", "transaction_type", TRANSACTION_TYPES),
    Check("status_accepted", "critical", "in_set", "status", TRANSACTION_STATUSES),
    Check("channel_accepted", "critical", "in_set", "channel", CHANNELS),
    Check("posting_date_not_null", "critical", "not_null", "posting_date"),
)

LOAN_CHECKS: tuple[Check, ...] = (
    Check("loan_id_not_null", "critical", "not_null", "loan_id"),
    Check("account_id_not_null", "critical", "not_null", "account_id"),
    Check("customer_id_not_null", "critical", "not_null", "customer_id"),
    Check("principal_positive", "critical", "gt", "principal", 0),
    Check("outstanding_non_negative", "critical", "ge", "outstanding_balance", 0),
    Check("interest_rate_range", "critical", "between", "interest_rate", (0, 0.30)),
    Check("status_accepted", "critical", "in_set", "status", LOAN_STATUSES),
)

CARD_CHECKS: tuple[Check, ...] = (
    Check("card_id_not_null", "critical", "not_null", "card_id"),
    Check("account_id_not_null", "critical", "not_null", "account_id"),
    Check("card_type_accepted", "critical", "in_set", "card_type", CARD_TYPES),
    Check("status_accepted", "critical", "in_set", "status", CARD_STATUSES),
)

BRANCH_CHECKS: tuple[Check, ...] = (
    Check("branch_id_not_null", "critical", "not_null", "branch_id"),
    Check("branch_code_not_null", "critical", "not_null", "branch_code"),
    Check("country_accepted", "critical", "in_set", "country_code", COUNTRY_CODES),
)

PRODUCT_CHECKS: tuple[Check, ...] = (
    Check("product_id_not_null", "critical", "not_null", "product_id"),
    Check("product_code_not_null", "critical", "not_null", "product_code"),
    Check("family_accepted", "critical", "in_set", "product_family", PRODUCT_FAMILIES),
    Check("currency_accepted", "critical", "in_set", "currency_code", CURRENCIES),
)

REFERENCE_CHECKS: tuple[Check, ...] = (
    Check("business_key_not_null", "critical", "not_null", "_business_key"),
)

EXCHANGE_RATE_CHECKS: tuple[Check, ...] = (
    Check("rate_date_not_null", "critical", "not_null", "rate_date"),
    Check("currency_accepted", "critical", "in_set", "currency_code", CURRENCIES),
    Check("eur_rate_positive", "critical", "gt", "eur_rate", 0),
)

MERCHANT_CHECKS: tuple[Check, ...] = (
    Check("mcc_not_null", "critical", "not_null", "mcc"),
    Check("category_name_not_null", "critical", "not_null", "category_name"),
)

CHECKS_BY_ENTITY: dict[str, tuple[Check, ...]] = {
    "customers": CUSTOMER_CHECKS,
    "accounts": ACCOUNT_CHECKS,
    "transactions": TRANSACTION_CHECKS,
    "loans": LOAN_CHECKS,
    "cards": CARD_CHECKS,
    "branches": BRANCH_CHECKS,
    "products": PRODUCT_CHECKS,
    "exchange_rates": EXCHANGE_RATE_CHECKS,
    "merchant_categories": MERCHANT_CHECKS,
}


def checks_for(entity: str) -> tuple[Check, ...]:
    try:
        return CHECKS_BY_ENTITY[entity]
    except KeyError as exc:
        raise KeyError(f"No quality checks registered for {entity}") from exc


def score_rows(entity: str, rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Split rows into valid and quarantined, and build a scorecard.

    Valid rows gain `_dq_warnings`. Quarantined rows gain `_violations`.
    The scorecard is one dict per rule: name, severity, failed_rows, passed_rows.
    """
    checks = checks_for(entity)
    valid: list[dict] = []
    quarantined: list[dict] = []
    failed_counts = {check.name: 0 for check in checks}
    for source in rows:
        row = dict(source)
        names = violations(checks, row)
        for name in names:
            failed_counts[name] += 1
        if should_quarantine(checks, names):
            row["_violations"] = names
            quarantined.append(row)
            continue
        row["_dq_warnings"] = ",".join(warning_violations(checks, names))
        valid.append(row)
    total = len(rows)
    scorecard = [
        {
            "rule_name": check.name,
            "severity": check.severity,
            "failed_rows": failed_counts[check.name],
            "passed_rows": total - failed_counts[check.name],
        }
        for check in checks
    ]
    return valid, quarantined, scorecard


def gate_decision(input_rows: int, valid_rows: int, scorecard: list[dict], ratio: float) -> str | None:
    """Return an error message when the batch should stop the pipeline."""
    if input_rows == 0:
        return None
    if valid_rows == 0:
        return "every row failed a critical quality check"
    critical_failed = 0
    for item in scorecard:
        if item["severity"] == "critical":
            critical_failed += int(item["failed_rows"])
    # A row can fail several critical rules. Compare the worst single rule
    # against the batch so one strict rule cannot be diluted by the others.
    worst = 0
    for item in scorecard:
        if item["severity"] == "critical":
            worst = max(worst, int(item["failed_rows"]))
    if input_rows and (worst / input_rows) > ratio:
        return (
            f"critical rule failure ratio {worst / input_rows:.2%} exceeds {ratio:.2%} "
            f"({critical_failed} critical failures across rules)"
        )
    return None
