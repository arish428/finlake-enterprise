"""Copy silver Delta tables into Postgres so dbt and Superset can query them.

The copy lands in `silver.load_*` and then replaces the live table. Dropping
the live table removes dependent dbt views; the dbt step recreates them.
"""

from __future__ import annotations

import logging

from delta.tables import DeltaTable

from finlake.config import batch_context, settings
from finlake.db import connect
from finlake.meta import assert_identifier, log_step
from finlake.spark_jobs.session import build_spark
from finlake.spark_jobs.tables import PUBLISHED_TABLES

logger = logging.getLogger("finlake.publish")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    batch_id, _as_of = batch_context()
    spark = build_spark("finlake-publish-warehouse", cfg)
    published = 0
    try:
        with connect(cfg.dwh_db, cfg) as conn:
            for entity in PUBLISHED_TABLES:
                published += publish_path(
                    spark, conn, cfg, f"s3a://{cfg.minio_bucket}/silver/{entity}", entity
                )
            published += publish_path(
                spark, conn, cfg, f"s3a://{cfg.minio_bucket}/quarantine/records", "quarantine"
            )
            log_step(conn, batch_id, "publish_warehouse", "success", published, "postgres silver replica")
        logger.info("Published %s warehouse tables", published)
    finally:
        spark.stop()


def publish_path(spark, conn, cfg, path: str, table: str) -> int:
    table = assert_identifier(table)
    if not DeltaTable.isDeltaTable(spark, path):
        logger.info("No Delta table at %s", path)
        return 0
    frame = spark.read.format("delta").load(path)
    count = frame.count()
    staging = f"silver.load_{table}"
    (
        frame.write.format("jdbc")
        .option("url", cfg.jdbc_url(cfg.dwh_db) + "?reWriteBatchedInserts=true")
        .option("dbtable", staging)
        .option("user", cfg.postgres_user)
        .option("password", cfg.postgres_password)
        .option("driver", "org.postgresql.Driver")
        .option("batchsize", "5000")
        .mode("overwrite")
        .save()
    )
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS silver.{table} CASCADE")
        cur.execute(f"ALTER TABLE silver.load_{table} RENAME TO {table}")
    conn.commit()
    logger.info("Published silver.%s (%s rows)", table, count)
    return 1


if __name__ == "__main__":
    main()
