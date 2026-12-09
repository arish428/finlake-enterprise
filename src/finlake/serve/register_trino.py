"""Register Delta tables in Trino's file metastore so SQL can see the lake."""

from __future__ import annotations

import logging
import os
import time

import trino
from trino.exceptions import TrinoUserError

from finlake.config import settings
from finlake.spark_jobs.tables import PUBLISHED_TABLES

logger = logging.getLogger("finlake.trino")

LAYERS = ("bronze", "silver")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    host = os.getenv("TRINO_HOST", "trino")
    port = int(os.getenv("TRINO_PORT", "8080"))
    connection = connect_with_retry(host, port)
    cursor = connection.cursor()
    bucket = cfg.minio_bucket
    for schema, location in (
        ("bronze", f"s3://{bucket}/bronze"),
        ("silver", f"s3://{bucket}/silver"),
        ("quarantine", f"s3://{bucket}/quarantine"),
    ):
        execute(cursor, f"CREATE SCHEMA IF NOT EXISTS lake.{schema} WITH (location = '{location}')")
    for layer in LAYERS:
        for entity in PUBLISHED_TABLES:
            register(cursor, layer, entity, f"s3://{bucket}/{layer}/{entity}")
    register(cursor, "quarantine", "records", f"s3://{bucket}/quarantine/records")
    logger.info("Trino lake catalog is registered")


def connect_with_retry(host: str, port: int):
    last_error: Exception | None = None
    for attempt in range(1, 16):
        try:
            connection = trino.dbapi.connect(host=host, port=port, user="finlake", catalog="lake")
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchall()
            return connection
        except Exception as exc:  # noqa: BLE001 - Trino may still be starting
            last_error = exc
            logger.info("Waiting for Trino (%s/15): %s", attempt, exc)
            time.sleep(4)
    raise RuntimeError(f"Trino did not become ready: {last_error}")


def register(cursor, schema: str, table: str, location: str) -> None:
    execute(
        cursor,
        f"CALL lake.system.unregister_table(schema_name => '{schema}', table_name => '{table}')",
        ignore=True,
    )
    execute(
        cursor,
        "CALL lake.system.register_table("
        f"schema_name => '{schema}', table_name => '{table}', table_location => '{location}')",
    )
    logger.info("Registered lake.%s.%s", schema, table)


def execute(cursor, sql: str, ignore: bool = False) -> None:
    try:
        cursor.execute(sql)
        try:
            cursor.fetchall()
        except Exception:
            pass
    except TrinoUserError:
        if not ignore:
            raise


if __name__ == "__main__":
    main()
