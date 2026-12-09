"""Land OLTP changes and reference files in the bronze Delta lake.

JDBC extracts are incremental on `updated_at`, re-reading the watermark
boundary so a tied timestamp cannot hide a row. Reference files are small
full snapshots and replace the bronze table on each run.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pyspark.sql import functions as F

from finlake.config import batch_context, settings
from finlake.db import connect
from finlake.meta import incremental_query, log_step, read_watermark, write_watermark
from finlake.spark_jobs.session import build_spark
from finlake.spark_jobs.tables import FILE_ENTITIES, JDBC_ENTITIES

logger = logging.getLogger("finlake.bronze")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    batch_id, as_of = batch_context()
    spark = build_spark("finlake-bronze-ingest", cfg)
    rows_landed = 0
    try:
        with connect(cfg.dwh_db, cfg) as conn:
            for entity in JDBC_ENTITIES:
                rows_landed += ingest_jdbc(spark, conn, cfg, entity, batch_id, as_of)
            for entity in FILE_ENTITIES:
                rows_landed += ingest_file(spark, cfg, entity, batch_id, as_of)
            log_step(conn, batch_id, "bronze_ingest", "success", rows_landed, "bronze delta append/snapshot")
        logger.info("Bronze ingest complete, rows landed=%s, batch=%s", rows_landed, batch_id)
    finally:
        spark.stop()


def ingest_jdbc(spark, conn, cfg, entity: str, batch_id: str, as_of: datetime) -> int:
    watermark = read_watermark(conn, "oltp", entity)
    query = incremental_query(entity, "updated_at", watermark)
    frame = (
        spark.read.format("jdbc")
        .option("url", cfg.jdbc_url(cfg.oltp_db))
        .option("dbtable", query)
        .option("user", cfg.postgres_user)
        .option("password", cfg.postgres_password)
        .option("driver", "org.postgresql.Driver")
        .option("fetchsize", "10000")
        .load()
    )
    stamped = stamp(frame, batch_id, as_of, "oltp", entity)
    count = stamped.count()
    if count == 0:
        logger.info("No changes for %s at watermark %s", entity, watermark.isoformat())
        return 0
    destination = f"s3a://{cfg.minio_bucket}/bronze/{entity}"
    stamped.coalesce(1).write.format("delta").mode("append").save(destination)
    batch_max = stamped.agg(F.max("updated_at").alias("max_ts")).collect()[0]["max_ts"]
    if batch_max is not None:
        if batch_max.tzinfo is None:
            batch_max = batch_max.replace(tzinfo=timezone.utc)
        new_watermark = max(batch_max, watermark)
        write_watermark(conn, "oltp", entity, new_watermark, batch_id, count)
    logger.info("Bronze %s appended %s rows", entity, count)
    return count


def ingest_file(spark, cfg, entity: str, batch_id: str, as_of: datetime) -> int:
    source = f"s3a://{cfg.minio_bucket}/landing/{entity}/{entity}.csv"
    frame = spark.read.option("header", True).option("inferSchema", False).csv(source)
    if entity == "exchange_rates":
        frame = (
            frame.withColumn("rate_date", F.to_date("rate_date"))
            .withColumn("currency_code", F.upper(F.trim(F.col("currency_code"))))
            .withColumn("eur_rate", F.col("eur_rate").cast("double"))
            .withColumn("rate_key", F.concat_ws("|", F.col("rate_date").cast("string"), F.col("currency_code")))
        )
    else:
        frame = frame.withColumn("mcc", F.trim(F.col("mcc"))).withColumn(
            "category_name", F.trim(F.col("category_name"))
        )
    stamped = stamp(frame, batch_id, as_of, "landing_file", entity)
    count = stamped.count()
    destination = f"s3a://{cfg.minio_bucket}/bronze/{entity}"
    (
        stamped.coalesce(1)
        .write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(destination)
    )
    logger.info("Bronze %s snapshot replaced with %s rows", entity, count)
    return count


def stamp(frame, batch_id: str, as_of: datetime, source_system: str, entity: str):
    return (
        frame.withColumn("_batch_id", F.lit(batch_id))
        .withColumn("_ingested_at", F.lit(as_of).cast("timestamp"))
        .withColumn("_source_system", F.lit(source_system))
        .withColumn("_source_table", F.lit(entity))
    )


if __name__ == "__main__":
    main()
