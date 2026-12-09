"""Shared business vocabularies. DQ rules, the generator, and dbt tests follow these sets."""

CUSTOMER_SEGMENTS = ("RETAIL", "PREMIUM", "PRIVATE", "SME")
RISK_RATINGS = ("LOW", "MEDIUM", "HIGH")
KYC_STATUSES = ("PENDING", "VERIFIED", "REJECTED")
GENDERS = ("F", "M", "X")
COUNTRY_CODES = ("FR", "BE", "CH", "LU", "DE")

ACCOUNT_STATUSES = ("ACTIVE", "DORMANT", "CLOSED", "FROZEN")
CURRENCIES = ("EUR", "USD", "GBP", "CHF")

TRANSACTION_TYPES = (
    "CARD_PURCHASE",
    "ATM_WITHDRAWAL",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "FEE",
    "INTEREST",
    "SALARY",
    "DIRECT_DEBIT",
    "LOAN_DISBURSEMENT",
    "LOAN_REPAYMENT",
)
TRANSACTION_STATUSES = ("POSTED", "PENDING", "REVERSED")
CHANNELS = ("BRANCH", "MOBILE", "WEB", "ATM", "POS", "BATCH")

LOAN_STATUSES = ("CURRENT", "LATE", "CLOSED", "DEFAULTED")
CARD_TYPES = ("DEBIT", "CREDIT")
CARD_STATUSES = ("ACTIVE", "BLOCKED", "EXPIRED", "CANCELLED")
PRODUCT_FAMILIES = ("CHECKING", "SAVINGS", "CREDIT_CARD", "LOAN", "MORTGAGE")

# Attributes whose change opens a new SCD2 customer version.
CUSTOMER_TRACKED_FIELDS = (
    "first_name",
    "last_name",
    "email",
    "phone",
    "address_line",
    "city",
    "state",
    "postal_code",
    "country_code",
    "customer_segment",
    "risk_rating",
    "kyc_status",
)

ACCOUNT_TRACKED_FIELDS = (
    "customer_id",
    "product_id",
    "branch_id",
    "currency_code",
    "status",
    "closed_date",
    "current_balance",
    "available_balance",
    "credit_limit",
)

OPEN_ENDED = "2999-12-31 00:00:00"
