"""Build the FinLake core-banking source and the CSV landing zone.

`auto` loads a one-year history when the simulation clock is empty and
otherwise advances the clock by one business day. Initial loads are seeded,
so rebuilding the source recreates the same customers and transactions.
Incremental loads are additive: attribute changes are what the SCD2 job
turns into new customer versions.
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import random
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from faker import Faker
from minio import Minio
from psycopg2.extras import execute_batch, execute_values

from finlake.config import settings
from finlake.db import connect
from finlake.domain import CHANNELS, CUSTOMER_SEGMENTS, RISK_RATINGS
from finlake.generate.reference import (
    BRANCHES,
    CITIES,
    MERCHANT_CATEGORIES,
    PRODUCTS,
    eur_rate,
    iter_days,
)

logger = logging.getLogger("finlake.generate")

HISTORY_START = date(2024, 7, 1)
INITIAL_END = date(2025, 6, 30)
N_CUSTOMERS = 1500
SEED = 42
SQL_PATH = Path(__file__).with_name("oltp.sql")

SPEND_TYPES = ("CARD_PURCHASE", "ATM_WITHDRAWAL", "TRANSFER_OUT", "FEE", "DIRECT_DEBIT")
INFLOW_TYPES = ("TRANSFER_IN", "INTEREST", "SALARY", "LOAN_DISBURSEMENT")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Generate FinLake OLTP data and landing files")
    parser.add_argument("--mode", choices=("auto", "initial", "incremental"), default="auto")
    args = parser.parse_args()
    cfg = settings()
    with connect(cfg.oltp_db, cfg) as conn:
        ensure_schema(conn)
        mode = resolve_mode(conn, args.mode)
        if mode == "initial":
            logger.info("Loading initial history %s to %s", HISTORY_START, INITIAL_END)
            truncate(conn)
            reset_watermarks(cfg)
            load_initial(conn)
            business_date = INITIAL_END
        else:
            business_date = advance_clock(conn)
            logger.info("Loading incremental business date %s", business_date)
            load_incremental(conn, business_date)
        write_clock(conn, business_date)
        export_and_upload(conn, cfg, HISTORY_START, business_date)
        conn.commit()
    logger.info("Source generation (%s) complete through %s", mode, business_date)


def ensure_schema(conn) -> None:
    sql = SQL_PATH.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()


def resolve_mode(conn, requested: str) -> str:
    if requested != "auto":
        return requested
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM ops.simulation_clock")
        count = cur.fetchone()[0]
    return "initial" if count == 0 else "incremental"


def truncate(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            TRUNCATE TABLE
                public.transactions,
                public.cards,
                public.loans,
                public.accounts,
                public.customers,
                public.exchange_rates,
                public.merchant_categories,
                public.products,
                public.branches,
                ops.simulation_clock
            """
        )
    conn.commit()


def reset_watermarks(cfg) -> None:
    try:
        with connect(cfg.dwh_db, cfg) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM meta.watermarks")
            conn.commit()
        logger.info("Reset warehouse watermarks so the rebuilt source is re-extracted")
    except Exception as exc:  # noqa: BLE001 - warehouse may not be migrated yet
        logger.warning("Could not reset watermarks: %s", exc)


def load_initial(conn) -> None:
    random.seed(SEED)
    fake = Faker("fr_FR")
    Faker.seed(SEED)
    opened = datetime(2010, 1, 1, tzinfo=timezone.utc)
    with conn.cursor() as cur:
        insert_branches_products(cur, opened)
        insert_merchants(cur, opened)
        customers = build_customers(fake, N_CUSTOMERS)
        insert(cur, "public.customers", CUSTOMER_COLUMNS, customers)
        accounts, cards, loans = build_accounts(customers)
        insert(cur, "public.accounts", ACCOUNT_COLUMNS, accounts)
        insert(cur, "public.cards", CARD_COLUMNS, cards)
        insert(cur, "public.loans", LOAN_COLUMNS, loans)
        transactions = build_history_transactions(accounts, loans)
        insert(cur, "public.transactions", TXN_COLUMNS, transactions)
        apply_balances(cur, accounts, transactions)
        insert_anomalies(cur, fake, at(INITIAL_END, 18, 0))
        insert_rates(cur, HISTORY_START, INITIAL_END)
    logger.info(
        "Initial source: %s customers, %s accounts, %s transactions",
        len(customers),
        len(accounts),
        len(transactions),
    )


def load_incremental(conn, business_date: date) -> None:
    random.seed(SEED + business_date.toordinal())
    fake = Faker("fr_FR")
    Faker.seed(SEED + business_date.toordinal())
    as_of = at(business_date, 16, 0)
    with conn.cursor() as cur:
        mutate_customers(cur, fake, business_date, as_of)
        mutate_accounts_and_cards(cur, business_date, as_of)
        new_customers = [
            list(row)
            for row in build_customers(fake, 20, id_start=next_id(cur, "customers", "customer_id"))
        ]
        created = at(business_date, 10, 0)
        for row in new_customers:
            row[CUSTOMER_COLUMNS.index("created_at")] = created
            row[CUSTOMER_COLUMNS.index("updated_at")] = created
        insert(cur, "public.customers", CUSTOMER_COLUMNS, new_customers)
        accounts, cards, loans = build_accounts(new_customers, id_cursors=cursors(cur))
        accounts = [list(row) for row in accounts]
        opened_idx = ACCOUNT_COLUMNS.index("opened_date")
        for account in accounts:
            account[opened_idx] = business_date
        insert(cur, "public.accounts", ACCOUNT_COLUMNS, accounts)
        insert(cur, "public.cards", CARD_COLUMNS, cards)
        insert(cur, "public.loans", LOAN_COLUMNS, loans)
        day_txns = build_day_transactions(cur, business_date)
        insert(cur, "public.transactions", TXN_COLUMNS, day_txns)
        refresh_touched_balances(cur, day_txns, as_of)
        insert_anomalies(cur, fake, at(business_date, 18, 0), transaction_only=True)
        insert_rates(cur, HISTORY_START, business_date)


def insert_branches_products(cur, opened: datetime) -> None:
    branch_rows = [
        (bid, code, name, city, region, country, opened_date, opened, opened)
        for bid, code, name, city, region, country, opened_date in BRANCHES
    ]
    insert(
        cur,
        "public.branches",
        ["branch_id", "branch_code", "branch_name", "city", "region", "country_code", "opened_date", "created_at", "updated_at"],
        branch_rows,
    )
    product_rows = [
        (pid, code, name, family, ccy, opened, opened)
        for pid, code, name, family, ccy in PRODUCTS
    ]
    insert(
        cur,
        "public.products",
        ["product_id", "product_code", "product_name", "product_family", "currency_code", "created_at", "updated_at"],
        product_rows,
    )


def insert_merchants(cur, opened: datetime) -> None:
    rows = [(mcc, name, group, opened, opened) for mcc, name, group in MERCHANT_CATEGORIES]
    insert(
        cur,
        "public.merchant_categories",
        ["mcc", "category_name", "category_group", "created_at", "updated_at"],
        rows,
    )


CUSTOMER_COLUMNS = [
    "customer_id", "customer_number", "first_name", "last_name", "email", "phone",
    "date_of_birth", "gender", "address_line", "city", "state", "postal_code",
    "country_code", "customer_segment", "risk_rating", "kyc_status",
    "onboarding_channel", "created_at", "updated_at",
]

ACCOUNT_COLUMNS = [
    "account_id", "account_number", "customer_id", "product_id", "branch_id",
    "currency_code", "status", "opened_date", "closed_date", "current_balance",
    "available_balance", "credit_limit", "created_at", "updated_at",
]

CARD_COLUMNS = [
    "card_id", "account_id", "card_number_masked", "card_type", "status",
    "issued_date", "expiry_date", "created_at", "updated_at",
]

LOAN_COLUMNS = [
    "loan_id", "account_id", "customer_id", "principal", "interest_rate",
    "term_months", "status", "start_date", "maturity_date", "outstanding_balance",
    "created_at", "updated_at",
]

TXN_COLUMNS = [
    "transaction_id", "account_id", "posted_at", "posting_date", "amount",
    "currency_code", "transaction_type", "channel", "merchant_name", "mcc",
    "status", "reference", "created_at", "updated_at",
]


def build_customers(fake: Faker, count: int, id_start: int = 1) -> list[tuple]:
    rows = []
    countries = ["FR", "FR", "FR", "BE", "BE", "CH", "LU", "DE"]
    for offset in range(count):
        customer_id = id_start + offset
        country = random.choice(countries)
        city, state, postal = random.choice(CITIES[country])
        segment = random.choices(CUSTOMER_SEGMENTS, weights=(62, 22, 6, 10))[0]
        risk = random.choices(RISK_RATINGS, weights=(70, 24, 6))[0]
        onboard = HISTORY_START + timedelta(days=random.randint(0, 300))
        created = at(onboard, 9, random.randint(0, 50))
        gender = random.choice(["F", "M", "X"])
        first = fake.first_name_female() if gender == "F" else fake.first_name_male()
        last = fake.last_name()
        rows.append(
            (
                customer_id,
                f"C{customer_id:08d}",
                first,
                last,
                f"{first}.{last}.{customer_id}@finlake.example".lower().replace(" ", ""),
                fake.phone_number(),
                date(random.randint(1955, 2002), random.randint(1, 12), random.randint(1, 28)),
                gender,
                fake.street_address().replace("\n", ", "),
                city,
                state,
                postal,
                country,
                segment,
                risk,
                random.choices(["VERIFIED", "PENDING", "REJECTED"], weights=(88, 10, 2))[0],
                random.choice(["BRANCH", "MOBILE", "WEB"]),
                created,
                created,
            )
        )
    return rows


def build_accounts(customers: list[tuple], id_cursors: dict | None = None) -> tuple[list, list, list]:
    account_id = 1 if not id_cursors else id_cursors["account_id"]
    card_id = 1 if not id_cursors else id_cursors["card_id"]
    loan_id = 1 if not id_cursors else id_cursors["loan_id"]
    accounts, cards, loans = [], [], []
    product_by_id = {row[0]: row for row in PRODUCTS}
    for customer in customers:
        customer_id = customer[0]
        country = customer[12]
        branch_id = branch_for_country(country)
        created = customer[17]
        opened = created.date()
        portfolio = [(1, "EUR")]
        if random.random() < 0.55:
            portfolio.append((2 if random.random() < 0.8 else 3, "EUR"))
        if country == "CH" and random.random() < 0.4:
            portfolio.append((10, "CHF"))
        elif country == "DE" and random.random() < 0.25:
            portfolio.append((9, "GBP"))
        elif random.random() < 0.12:
            portfolio.append((4, "USD"))
        if random.random() < 0.32:
            portfolio.append((5 if random.random() < 0.75 else 6, "EUR"))
        if random.random() < 0.12:
            portfolio.append((7, "EUR"))
        if random.random() < 0.04:
            portfolio.append((8, "EUR"))
        for product_id, currency in portfolio:
            family = product_by_id[product_id][3]
            limit = money(random.choice([2000, 3500, 5000, 8000])) if family == "CREDIT_CARD" else money(0)
            accounts.append(
                (
                    account_id,
                    f"FL{account_id:010d}",
                    customer_id,
                    product_id,
                    branch_id,
                    currency,
                    "ACTIVE",
                    opened,
                    None,
                    money(0),
                    limit,
                    limit,
                    created,
                    created,
                )
            )
            if family in {"CHECKING", "CREDIT_CARD"}:
                card_type = "CREDIT" if family == "CREDIT_CARD" else "DEBIT"
                cards.append(
                    (
                        card_id,
                        account_id,
                        f"**** **** **** {random.randint(0, 9999):04d}",
                        card_type,
                        "ACTIVE",
                        opened,
                        date(opened.year + 4, opened.month, min(opened.day, 28)),
                        created,
                        created,
                    )
                )
                card_id += 1
            if family in {"LOAN", "MORTGAGE"}:
                principal = money(random.randint(40, 250) * 100 if family == "LOAN" else random.randint(800, 4500) * 100)
                rate = Decimal(f"{random.uniform(0.029, 0.119):.4f}")
                term = 48 if family == "LOAN" else random.choice([180, 240, 300])
                outstanding = money(float(principal) * random.uniform(0.35, 0.92))
                start = opened
                maturity = date(start.year + term // 12, start.month, min(start.day, 28))
                loans.append(
                    (
                        loan_id,
                        account_id,
                        customer_id,
                        principal,
                        rate,
                        term,
                        random.choices(["CURRENT", "LATE", "CLOSED"], weights=(82, 12, 6))[0],
                        start,
                        maturity,
                        outstanding,
                        created,
                        created,
                    )
                )
                loan_id += 1
            account_id += 1
    return accounts, cards, loans


def build_history_transactions(accounts: list[tuple], loans: list[tuple]) -> list[tuple]:
    loan_accounts = {loan[1] for loan in loans}
    txn_id = 1_000_000_000
    rows: list[tuple] = []
    mccs = [item[0] for item in MERCHANT_CATEGORIES]
    merchants = [item[1] for item in MERCHANT_CATEGORIES]
    for account in accounts:
        account_id, _, _, product_id, _, currency, _, opened, *_rest = account
        family = next(row[3] for row in PRODUCTS if row[0] == product_id)
        count = {"CHECKING": 16, "SAVINGS": 5, "CREDIT_CARD": 12, "LOAN": 6, "MORTGAGE": 6}[family]
        for _ in range(count):
            span = max((INITIAL_END - opened).days, 1)
            posting = opened + timedelta(days=random.randint(0, span))
            if posting > INITIAL_END:
                posting = INITIAL_END
            txn_type, amount = sample_amount(family, account_id in loan_accounts)
            merchant = None
            mcc = None
            channel = random.choice(CHANNELS)
            if txn_type == "CARD_PURCHASE":
                pick = random.randrange(len(mccs))
                mcc = mccs[pick]
                merchant = merchants[pick]
                channel = random.choice(["POS", "WEB", "MOBILE"])
            elif txn_type == "ATM_WITHDRAWAL":
                mcc = "6011"
                merchant = "ATM"
                channel = "ATM"
            elif txn_type in {"SALARY", "DIRECT_DEBIT", "FEE", "INTEREST"}:
                channel = "BATCH"
            posted = at(posting, random.randint(6, 21), random.randint(0, 59))
            rows.append(
                (
                    txn_id,
                    account_id,
                    posted,
                    posting,
                    money(amount),
                    currency,
                    txn_type,
                    channel,
                    merchant,
                    mcc,
                    "POSTED",
                    f"REF{txn_id}",
                    posted,
                    posted,
                )
            )
            txn_id += 1
    return rows


def sample_amount(family: str, is_loan: bool) -> tuple[str, float]:
    if family == "CREDIT_CARD":
        if random.random() < 0.18:
            return "TRANSFER_IN", random.uniform(40, 900)
        return "CARD_PURCHASE", -random.uniform(8, 220)
    if is_loan:
        if random.random() < 0.25:
            return "LOAN_DISBURSEMENT", random.uniform(1000, 8000)
        return "LOAN_REPAYMENT", -random.uniform(80, 900)
    if family == "SAVINGS":
        if random.random() < 0.7:
            return "TRANSFER_IN", random.uniform(50, 1500)
        return "TRANSFER_OUT", -random.uniform(40, 800)
    roll = random.random()
    if roll < 0.12:
        return "SALARY", random.uniform(1400, 5200)
    if roll < 0.45:
        return "CARD_PURCHASE", -random.uniform(6, 180)
    if roll < 0.58:
        return "ATM_WITHDRAWAL", -random.uniform(20, 300)
    if roll < 0.78:
        return "DIRECT_DEBIT", -random.uniform(15, 250)
    if roll < 0.88:
        return "TRANSFER_IN", random.uniform(20, 700)
    if roll < 0.96:
        return "TRANSFER_OUT", -random.uniform(20, 600)
    return "FEE", -random.uniform(2, 18)


def apply_balances(cur, accounts: list[tuple], transactions: list[tuple]) -> None:
    totals: dict[int, float] = {}
    last_ts: dict[int, datetime] = {}
    for txn in transactions:
        account_id = txn[1]
        if account_id is None:
            continue
        totals[account_id] = totals.get(account_id, 0.0) + float(txn[4])
        last_ts[account_id] = txn[12]
    updates = []
    for account in accounts:
        account_id = account[0]
        limit = float(account[11])
        balance = round(totals.get(account_id, 0.0), 2)
        available = round(balance + limit, 2)
        updates.append((money(balance), money(available), last_ts.get(account_id, account[13]), account_id))
    execute_batch(
        cur,
        """
        UPDATE public.accounts
        SET current_balance = %s, available_balance = %s, updated_at = %s
        WHERE account_id = %s
        """,
        updates,
        page_size=500,
    )


def insert_anomalies(cur, fake: Faker, as_of: datetime, transaction_only: bool = False) -> None:
    # Stay on the simulation clock. Wall-clock timestamps would push the
    # watermark past every later business day and the incremental extract
    # would see nothing.
    now = as_of
    if not transaction_only:
        dirty_customers = []
        for offset, country, segment in ((0, "XX", "RETAIL"), (1, "FR", "VIP"), (2, "ZZ", "SME")):
            customer_id = 8_000_001 + offset
            dirty_customers.append(
                (
                    customer_id, f"C{customer_id:08d}", "Bad", "Record", "not-an-email",
                    "000", date(1990, 1, 1), "M", "1 Nowhere", "Paris", "Ile-de-France",
                    "75001", country, segment, "LOW", "VERIFIED", "WEB", now, now,
                )
            )
        insert(cur, "public.customers", CUSTOMER_COLUMNS, dirty_customers)
        cur.execute(
            """
            UPDATE public.customers
            SET email = 'not-an-email', updated_at = %s
            WHERE customer_id IN (1, 2, 3, 4)
            """,
            (now,),
        )
    start = next_id(cur, "transactions", "transaction_id")
    bad = []
    samples = [
        (None, money(25), "EUR", "CARD_PURCHASE", "POS"),
        (None, money(40), "EUR", "ATM_WITHDRAWAL", "ATM"),
        (1, money(0), "EUR", "FEE", "BATCH"),
        (1, money(0), "EUR", "CARD_PURCHASE", "POS"),
        (2, money(-12), "XXX", "CARD_PURCHASE", "WEB"),
        (2, money(80), "ABC", "TRANSFER_IN", "WEB"),
        (3, money(-10), "EUR", "UNKNOWN", "MOBILE"),
    ]
    for offset, (account_id, amount, currency, txn_type, channel) in enumerate(samples):
        txn_id = start + offset
        bad.append(
            (
                txn_id, account_id, now, now.date(), amount, currency, txn_type, channel,
                None, None, "POSTED", f"BAD{txn_id}", now, now,
            )
        )
    insert(cur, "public.transactions", TXN_COLUMNS, bad)


def insert_rates(cur, start: date, end: date) -> None:
    cur.execute("DELETE FROM public.exchange_rates")
    now = datetime(end.year, end.month, end.day, 18, 0, tzinfo=timezone.utc)
    rows = []
    for day in iter_days(start, end):
        for currency in ("EUR", "USD", "GBP", "CHF"):
            rows.append((day, currency, Decimal(f"{eur_rate(currency, day):.6f}"), now, now))
    insert(
        cur,
        "public.exchange_rates",
        ["rate_date", "currency_code", "eur_rate", "created_at", "updated_at"],
        rows,
    )


def mutate_customers(cur, fake: Faker, business_date: date, as_of: datetime) -> None:
    cur.execute(
        """
        SELECT customer_id, country_code, customer_segment, risk_rating
        FROM public.customers
        WHERE customer_id < 8000000
        """
    )
    people = cur.fetchall()
    picked = random.sample(people, k=max(1, len(people) // 12))
    updates = []
    for customer_id, country, segment, risk in picked:
        kind = random.choice(["city", "segment", "risk"])
        if kind == "city":
            city, state, postal = random.choice(CITIES.get(country.strip(), CITIES["FR"]))
            updates.append(
                ("UPDATE public.customers SET city=%s, state=%s, postal_code=%s, address_line=%s, updated_at=%s WHERE customer_id=%s",
                 (city, state, postal, fake.street_address().replace("\n", ", "), as_of, customer_id))
            )
        elif kind == "segment":
            choices = [item for item in CUSTOMER_SEGMENTS if item != segment]
            updates.append(
                ("UPDATE public.customers SET customer_segment=%s, updated_at=%s WHERE customer_id=%s",
                 (random.choice(choices), as_of, customer_id))
            )
        else:
            choices = [item for item in RISK_RATINGS if item != risk]
            updates.append(
                ("UPDATE public.customers SET risk_rating=%s, updated_at=%s WHERE customer_id=%s",
                 (random.choice(choices), as_of, customer_id))
            )
    for sql, params in updates:
        cur.execute(sql, params)
    logger.info("SCD2 source changes on %s customers for %s", len(updates), business_date)


def mutate_accounts_and_cards(cur, business_date: date, as_of: datetime) -> None:
    cur.execute(
        "SELECT account_id FROM public.accounts WHERE status = 'ACTIVE'"
    )
    account_ids = [row[0] for row in cur.fetchall()]
    if not account_ids:
        return
    dormant = random.sample(account_ids, k=max(1, len(account_ids) // 40))
    execute_batch(
        cur,
        "UPDATE public.accounts SET status='DORMANT', updated_at=%s WHERE account_id=%s",
        [(as_of, account_id) for account_id in dormant],
    )
    cur.execute("SELECT card_id FROM public.cards WHERE status = 'ACTIVE' LIMIT 500")
    card_ids = [row[0] for row in cur.fetchall()]
    blocked = random.sample(card_ids, k=min(8, len(card_ids)))
    execute_batch(
        cur,
        "UPDATE public.cards SET status='BLOCKED', updated_at=%s WHERE card_id=%s",
        [(as_of, card_id) for card_id in blocked],
    )
    logger.info("SCD1 updates: %s dormant accounts, %s blocked cards", len(dormant), len(blocked))


def build_day_transactions(cur, business_date: date) -> list[tuple]:
    cur.execute(
        """
        SELECT a.account_id, a.currency_code, p.product_family
        FROM public.accounts a
        JOIN public.products p ON p.product_id = a.product_id
        WHERE a.status = 'ACTIVE' AND a.customer_id < 8000000
        """
    )
    accounts = cur.fetchall()
    sample = random.sample(accounts, k=max(1, len(accounts) // 3))
    txn_id = next_id(cur, "transactions", "transaction_id")
    rows = []
    for account_id, currency, family in sample:
        for _ in range(random.randint(1, 2)):
            txn_type, amount = sample_amount(family, family in {"LOAN", "MORTGAGE"})
            posted = at(business_date, random.randint(7, 20), random.randint(0, 59))
            rows.append(
                (
                    txn_id, account_id, posted, business_date, money(amount), currency.strip(),
                    txn_type, random.choice(["MOBILE", "WEB", "POS", "BATCH"]),
                    None, None, "POSTED", f"REF{txn_id}", posted, posted,
                )
            )
            txn_id += 1
    logger.info("Incremental transactions: %s", len(rows))
    return rows


def refresh_touched_balances(cur, transactions: list[tuple], as_of: datetime) -> None:
    totals: dict[int, float] = {}
    for txn in transactions:
        if txn[1] is None:
            continue
        totals[txn[1]] = totals.get(txn[1], 0.0) + float(txn[4])
    if not totals:
        return
    cur.execute(
        "SELECT account_id, current_balance, credit_limit FROM public.accounts WHERE account_id = ANY(%s)",
        (list(totals),),
    )
    updates = []
    for account_id, balance, limit in cur.fetchall():
        new_balance = round(float(balance) + totals[account_id], 2)
        available = round(new_balance + float(limit), 2)
        updates.append((money(new_balance), money(available), as_of, account_id))
    execute_batch(
        cur,
        """
        UPDATE public.accounts
        SET current_balance=%s, available_balance=%s, updated_at=%s
        WHERE account_id=%s
        """,
        updates,
    )


def write_clock(conn, business_date: date) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ops.simulation_clock (clock_id, business_date, history_start, updated_at)
            VALUES (1, %s, %s, NOW())
            ON CONFLICT (clock_id) DO UPDATE
            SET business_date = EXCLUDED.business_date, updated_at = NOW()
            """,
            (business_date, HISTORY_START),
        )


def advance_clock(conn) -> date:
    with conn.cursor() as cur:
        cur.execute("SELECT business_date FROM ops.simulation_clock WHERE clock_id = 1")
        row = cur.fetchone()
    if row is None:
        raise RuntimeError("Incremental generation requires an initial load")
    return row[0] + timedelta(days=1)


def export_and_upload(conn, cfg, start: date, end: date) -> None:
    folder = data_dir()
    rates_path = folder / "exchange_rates.csv"
    merchants_path = folder / "merchant_categories.csv"
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT rate_date, currency_code, eur_rate
            FROM public.exchange_rates
            WHERE rate_date BETWEEN %s AND %s
            ORDER BY rate_date, currency_code
            """,
            (start, end),
        )
        write_csv(rates_path, ["rate_date", "currency_code", "eur_rate"], cur.fetchall())
        cur.execute(
            "SELECT mcc, category_name, category_group FROM public.merchant_categories ORDER BY mcc"
        )
        write_csv(merchants_path, ["mcc", "category_name", "category_group"], cur.fetchall())
    client = Minio(
        cfg.minio_endpoint,
        access_key=cfg.minio_access_key,
        secret_key=cfg.minio_secret_key,
        secure=cfg.minio_secure,
    )
    if not client.bucket_exists(cfg.minio_bucket):
        client.make_bucket(cfg.minio_bucket)
    client.fput_object(cfg.minio_bucket, "landing/exchange_rates/exchange_rates.csv", str(rates_path))
    client.fput_object(
        cfg.minio_bucket,
        "landing/merchant_categories/merchant_categories.csv",
        str(merchants_path),
    )
    logger.info("Uploaded landing files to s3://%s/landing/", cfg.minio_bucket)


def write_csv(path: Path, header: list[str], rows: list[tuple]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow([value.isoformat() if hasattr(value, "isoformat") else value for value in row])


def data_dir() -> Path:
    raw = os.getenv("FINLAKE_DATA_DIR", "/opt/finlake/data")
    path = Path(raw)
    try:
        path.mkdir(parents=True, exist_ok=True)
        return path
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "finlake"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def insert(cur, table: str, columns: list[str], rows: list[tuple]) -> None:
    if not rows:
        return
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES %s"
    execute_values(cur, sql, rows, page_size=1000)


def next_id(cur, table: str, column: str) -> int:
    # Ids at 8_000_000 and above are reserved for injected anomalies.
    cur.execute(
        f"SELECT COALESCE(MAX({column}), 0) + 1 FROM public.{table} WHERE {column} < 8000000"
    )
    return int(cur.fetchone()[0])


def cursors(cur) -> dict:
    return {
        "account_id": next_id(cur, "accounts", "account_id"),
        "card_id": next_id(cur, "cards", "card_id"),
        "loan_id": next_id(cur, "loans", "loan_id"),
    }


def branch_for_country(country: str) -> int:
    mapping = {"FR": [1, 2, 3], "BE": [4, 5], "CH": [6, 7], "LU": [8], "DE": [1, 4]}
    return random.choice(mapping.get(country, [1]))


def at(day: date, hour: int, minute: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def money(value: float) -> Decimal:
    return Decimal(f"{value:.2f}")
