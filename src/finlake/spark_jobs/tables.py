"""Physical layout of the lake. Names stay aligned with dbt sources."""

from __future__ import annotations

from finlake.domain import ACCOUNT_TRACKED_FIELDS, CUSTOMER_TRACKED_FIELDS

JDBC_ENTITIES = (
    "branches",
    "products",
    "customers",
    "accounts",
    "cards",
    "loans",
    "transactions",
)

FILE_ENTITIES = ("exchange_rates", "merchant_categories")

# Silver write mode. SCD2 keeps history. SCD1 and facts are current-state merges.
# Snapshots are full refreshes of small reference files.
SILVER_MODE = {
    "customers": "scd2",
    "accounts": "scd1",
    "cards": "scd1",
    "loans": "scd1",
    "transactions": "scd1",
    "branches": "scd1",
    "products": "scd1",
    "exchange_rates": "snapshot",
    "merchant_categories": "snapshot",
}

PRIMARY_KEYS = {
    "customers": "customer_id",
    "accounts": "account_id",
    "cards": "card_id",
    "loans": "loan_id",
    "transactions": "transaction_id",
    "branches": "branch_id",
    "products": "product_id",
    "exchange_rates": "rate_key",
    "merchant_categories": "mcc",
}

TRACKED = {
    "customers": CUSTOMER_TRACKED_FIELDS,
    "accounts": ACCOUNT_TRACKED_FIELDS,
}

PUBLISHED_TABLES = (
    "customers",
    "accounts",
    "cards",
    "loans",
    "transactions",
    "branches",
    "products",
    "exchange_rates",
    "merchant_categories",
)
