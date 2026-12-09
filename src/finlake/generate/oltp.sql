CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS ops.simulation_clock (
    clock_id       INTEGER PRIMARY KEY,
    business_date  DATE NOT NULL,
    history_start  DATE NOT NULL,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.branches (
    branch_id     BIGINT PRIMARY KEY,
    branch_code   TEXT NOT NULL UNIQUE,
    branch_name   TEXT NOT NULL,
    city          TEXT NOT NULL,
    region        TEXT NOT NULL,
    country_code  CHAR(2) NOT NULL,
    opened_date   DATE NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.products (
    product_id      BIGINT PRIMARY KEY,
    product_code    TEXT NOT NULL UNIQUE,
    product_name    TEXT NOT NULL,
    product_family  TEXT NOT NULL,
    currency_code   CHAR(3) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.customers (
    customer_id          BIGINT PRIMARY KEY,
    customer_number      TEXT NOT NULL UNIQUE,
    first_name           TEXT,
    last_name            TEXT,
    email                TEXT,
    phone                TEXT,
    date_of_birth        DATE,
    gender               TEXT,
    address_line         TEXT,
    city                 TEXT,
    state                TEXT,
    postal_code          TEXT,
    country_code         CHAR(2),
    customer_segment     TEXT,
    risk_rating          TEXT,
    kyc_status           TEXT,
    onboarding_channel   TEXT,
    created_at           TIMESTAMPTZ NOT NULL,
    updated_at           TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.accounts (
    account_id          BIGINT PRIMARY KEY,
    account_number      TEXT NOT NULL UNIQUE,
    customer_id         BIGINT NOT NULL,
    product_id          BIGINT NOT NULL,
    branch_id           BIGINT NOT NULL,
    currency_code       CHAR(3) NOT NULL,
    status              TEXT NOT NULL,
    opened_date         DATE NOT NULL,
    closed_date         DATE,
    current_balance     NUMERIC(18, 2) NOT NULL,
    available_balance   NUMERIC(18, 2) NOT NULL,
    credit_limit        NUMERIC(18, 2) NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ NOT NULL,
    updated_at          TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.cards (
    card_id              BIGINT PRIMARY KEY,
    account_id           BIGINT NOT NULL,
    card_number_masked   TEXT NOT NULL,
    card_type            TEXT NOT NULL,
    status               TEXT NOT NULL,
    issued_date          DATE NOT NULL,
    expiry_date          DATE NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL,
    updated_at           TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.loans (
    loan_id               BIGINT PRIMARY KEY,
    account_id            BIGINT NOT NULL,
    customer_id           BIGINT NOT NULL,
    principal             NUMERIC(18, 2) NOT NULL,
    interest_rate         NUMERIC(8, 4) NOT NULL,
    term_months           INTEGER NOT NULL,
    status                TEXT NOT NULL,
    start_date            DATE NOT NULL,
    maturity_date         DATE NOT NULL,
    outstanding_balance   NUMERIC(18, 2) NOT NULL,
    created_at            TIMESTAMPTZ NOT NULL,
    updated_at            TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.transactions (
    transaction_id    BIGINT PRIMARY KEY,
    account_id        BIGINT,
    posted_at         TIMESTAMPTZ,
    posting_date      DATE,
    amount            NUMERIC(18, 2),
    currency_code     CHAR(3),
    transaction_type  TEXT,
    channel           TEXT,
    merchant_name     TEXT,
    mcc               TEXT,
    status            TEXT,
    reference         TEXT,
    created_at        TIMESTAMPTZ NOT NULL,
    updated_at        TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS public.exchange_rates (
    rate_date      DATE NOT NULL,
    currency_code  CHAR(3) NOT NULL,
    eur_rate       NUMERIC(18, 8) NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL,
    updated_at     TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (rate_date, currency_code)
);

CREATE TABLE IF NOT EXISTS public.merchant_categories (
    mcc             TEXT PRIMARY KEY,
    category_name   TEXT NOT NULL,
    category_group  TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_customers_updated_at ON public.customers (updated_at);
CREATE INDEX IF NOT EXISTS ix_accounts_updated_at ON public.accounts (updated_at);
CREATE INDEX IF NOT EXISTS ix_accounts_customer ON public.accounts (customer_id);
CREATE INDEX IF NOT EXISTS ix_transactions_updated_at ON public.transactions (updated_at);
CREATE INDEX IF NOT EXISTS ix_transactions_account ON public.transactions (account_id);
CREATE INDEX IF NOT EXISTS ix_loans_updated_at ON public.loans (updated_at);
CREATE INDEX IF NOT EXISTS ix_cards_updated_at ON public.cards (updated_at);
