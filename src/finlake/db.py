"""Small Postgres helpers for control tables and the OLTP generator."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg2
from psycopg2.extensions import connection as PgConnection

from finlake.config import Settings, settings


@contextmanager
def connect(database: str, cfg: Settings | None = None) -> Iterator[PgConnection]:
    cfg = cfg or settings()
    conn = psycopg2.connect(
        host=cfg.postgres_host,
        port=cfg.postgres_port,
        user=cfg.postgres_user,
        password=cfg.postgres_password,
        dbname=database,
    )
    try:
        yield conn
    finally:
        conn.close()
