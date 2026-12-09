"""Watermarks and batch bookkeeping stored in the warehouse database."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]*$")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def assert_identifier(name: str) -> str:
    if not IDENTIFIER.fullmatch(name):
        raise ValueError(f"Unsafe SQL identifier: {name}")
    return name


def read_watermark(conn: Any, source_system: str, entity_name: str) -> datetime:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT watermark_ts
            FROM meta.watermarks
            WHERE source_system = %s AND entity_name = %s
            """,
            (source_system, entity_name),
        )
        row = cur.fetchone()
    if row is None:
        return EPOCH
    value = row[0]
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def write_watermark(
    conn: Any,
    source_system: str,
    entity_name: str,
    watermark_ts: datetime,
    batch_id: str,
    rows_read: int,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO meta.watermarks
                (source_system, entity_name, watermark_ts, last_batch_id, rows_read, updated_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (source_system, entity_name)
            DO UPDATE SET
                watermark_ts = EXCLUDED.watermark_ts,
                last_batch_id = EXCLUDED.last_batch_id,
                rows_read = EXCLUDED.rows_read,
                updated_at = NOW()
            """,
            (source_system, entity_name, watermark_ts, batch_id, rows_read),
        )
    conn.commit()


def incremental_query(table: str, watermark_column: str, watermark_ts: datetime) -> str:
    """JDBC subquery that re-reads the watermark boundary.

    The boundary row is extracted again on purpose. Silver merges are
    idempotent, so an equal timestamp cannot drop a row committed later
    with the same clock value. The timestamp is formatted by us, not
    concatenated from external input.
    """
    table = assert_identifier(table)
    watermark_column = assert_identifier(watermark_column)
    if watermark_ts.tzinfo is None:
        watermark_ts = watermark_ts.replace(tzinfo=timezone.utc)
    else:
        watermark_ts = watermark_ts.astimezone(timezone.utc)
    literal = watermark_ts.strftime("%Y-%m-%d %H:%M:%S+00")
    return (
        f"(SELECT * FROM public.{table} "
        f"WHERE {watermark_column} >= TIMESTAMPTZ '{literal}') AS src"
    )


def replace_dq_results(
    conn: Any,
    batch_id: str,
    entity_name: str,
    scorecard: list[dict],
    checked_at: datetime,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM meta.dq_results WHERE batch_id = %s AND entity_name = %s",
            (batch_id, entity_name),
        )
        for item in scorecard:
            cur.execute(
                """
                INSERT INTO meta.dq_results
                    (batch_id, entity_name, rule_name, severity, failed_rows, passed_rows, checked_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    batch_id,
                    entity_name,
                    item["rule_name"],
                    item["severity"],
                    int(item["failed_rows"]),
                    int(item["passed_rows"]),
                    checked_at,
                ),
            )
    conn.commit()


def log_step(
    conn: Any,
    batch_id: str,
    step_name: str,
    status: str,
    rows_written: int | None,
    details: str,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO meta.batch_runs
                (batch_id, pipeline_name, step_name, status, rows_written, finished_at, details)
            VALUES (%s, 'finlake_daily_lakehouse', %s, %s, %s, NOW(), %s)
            ON CONFLICT (batch_id, step_name) DO UPDATE SET
                status = EXCLUDED.status,
                rows_written = EXCLUDED.rows_written,
                finished_at = EXCLUDED.finished_at,
                details = EXCLUDED.details
            """,
            (batch_id, step_name, status, rows_written, details),
        )
    conn.commit()
