"""Conform bronze batches into silver Delta tables.

Critical quality failures are quarantined. Customer changes are applied as
SCD Type 2 with the unit-tested classifier. Every other entity is an
idempotent Delta MERGE (SCD Type 1 / upsert) or a full snapshot.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime

from delta.tables import DeltaTable
from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DateType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from finlake.config import batch_context, settings
from finlake.db import connect
from finlake.meta import log_step, replace_dq_results
from finlake.quality.rules import gate_decision, score_rows
from finlake.quality.scd import OPEN_END, classify_scd2
from finlake.spark_jobs.session import build_spark
from finlake.spark_jobs.tables import PRIMARY_KEYS, PUBLISHED_TABLES, SILVER_MODE, TRACKED

logger = logging.getLogger("finlake.silver")

CUSTOMER_SCHEMA = StructType(
    [
        StructField("customer_sk", StringType(), False),
        StructField("customer_id", LongType(), False),
        StructField("customer_number", StringType(), True),
        StructField("first_name", StringType(), True),
        StructField("last_name", StringType(), True),
        StructField("email", StringType(), True),
        StructField("phone", StringType(), True),
        StructField("date_of_birth", DateType(), True),
        StructField("gender", StringType(), True),
        StructField("address_line", StringType(), True),
        StructField("city", StringType(), True),
        StructField("state", StringType(), True),
        StructField("postal_code", StringType(), True),
        StructField("country_code", StringType(), True),
        StructField("customer_segment", StringType(), True),
        StructField("risk_rating", StringType(), True),
        StructField("kyc_status", StringType(), True),
        StructField("onboarding_channel", StringType(), True),
        StructField("created_at", TimestampType(), True),
        StructField("updated_at", TimestampType(), True),
        StructField("record_hash", StringType(), False),
        StructField("effective_from", TimestampType(), False),
        StructField("effective_to", TimestampType(), False),
        StructField("is_current", BooleanType(), False),
        StructField("_dq_warnings", StringType(), True),
        StructField("_batch_id", StringType(), False),
        StructField("_processed_at", TimestampType(), False),
    ]
)

CUSTOMER_COLUMNS = [field.name for field in CUSTOMER_SCHEMA.fields]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    batch_id, as_of = batch_context()
    spark = build_spark("finlake-silver-transform", cfg)
    written = 0
    try:
        with connect(cfg.dwh_db, cfg) as conn:
            for entity in list(PUBLISHED_TABLES):
                written += transform_entity(spark, conn, cfg, entity, batch_id, as_of)
            log_step(conn, batch_id, "silver_transform", "success", written, "silver delta merge")
        logger.info("Silver transform complete, rows written=%s, batch=%s", written, batch_id)
    finally:
        spark.stop()


def transform_entity(spark, conn, cfg, entity: str, batch_id: str, as_of: datetime) -> int:
    bronze = f"s3a://{cfg.minio_bucket}/bronze/{entity}"
    if not DeltaTable.isDeltaTable(spark, bronze):
        logger.info("Skipping %s, bronze table is absent", entity)
        return 0
    frame = spark.read.format("delta").load(bronze).filter(F.col("_batch_id") == batch_id)
    key = PRIMARY_KEYS[entity]
    if entity == "exchange_rates" and "rate_key" not in frame.columns:
        frame = frame.withColumn(
            "rate_key",
            F.concat_ws("|", F.col("rate_date").cast("string"), F.col("currency_code")),
        )
    total_before = frame.count()
    if total_before == 0:
        logger.info("No bronze rows for %s in batch %s", entity, batch_id)
        return 0
    frame = dedupe(frame, key).cache()
    deduped = frame.count()
    rows = [clean_row(row.asDict(recursive=True)) for row in frame.toLocalIterator()]
    valid, quarantined, scorecard = score_rows(entity, rows)
    scorecard.append(
        {
            "rule_name": "duplicate_collapsed",
            "severity": "warning",
            "failed_rows": total_before - deduped,
            "passed_rows": deduped,
        }
    )
    write_quarantine(spark, cfg, entity, quarantined, batch_id, as_of)
    replace_dq_results(conn, batch_id, entity, scorecard, _aware(as_of))
    decision = gate_decision(deduped, len(valid), scorecard, cfg.dq_critical_fail_ratio)
    if decision:
        raise RuntimeError(f"{entity}: {decision}")
    mode = SILVER_MODE[entity]
    if mode == "scd2":
        written = apply_scd2(spark, cfg, valid, batch_id, as_of)
    elif mode == "snapshot":
        written = overwrite_snapshot(spark, cfg, frame, valid, key, batch_id, as_of, entity)
    else:
        written = merge_current(spark, cfg, frame, valid, key, batch_id, as_of, entity)
    frame.unpersist()
    logger.info(
        "Silver %s mode=%s valid=%s quarantined=%s written=%s",
        entity,
        mode,
        len(valid),
        len(quarantined),
        written,
    )
    return written


def apply_scd2(spark, cfg, valid: list[dict], batch_id: str, as_of: datetime) -> int:
    destination = f"s3a://{cfg.minio_bucket}/silver/customers"
    existing_rows: list[dict] = []
    if DeltaTable.isDeltaTable(spark, destination):
        existing = spark.read.format("delta").load(destination)
        existing_rows = [clean_row(row.asDict(recursive=True)) for row in existing.toLocalIterator()]
    plan = classify_scd2(
        existing_rows,
        valid,
        business_key="customer_id",
        tracked_fields=TRACKED["customers"],
        surrogate_column="customer_sk",
        as_of=as_of,
    )
    if plan.keys_to_close:
        close_frame = spark.createDataFrame(
            [(int(key), plan.close_at[key]) for key in plan.keys_to_close],
            "customer_id long, effective_to timestamp",
        )
        DeltaTable.forPath(spark, destination).alias("t").merge(
            close_frame.alias("s"),
            "t.customer_id = s.customer_id AND t.is_current = true",
        ).whenMatchedUpdate(
            set={"is_current": "false", "effective_to": "s.effective_to"}
        ).execute()
    if not plan.rows_to_insert:
        return 0
    payload = [project_customer(row, batch_id, as_of) for row in plan.rows_to_insert]
    insert_frame = spark.createDataFrame(payload, CUSTOMER_SCHEMA)
    mode = "append" if DeltaTable.isDeltaTable(spark, destination) else "overwrite"
    insert_frame.coalesce(1).write.format("delta").mode(mode).save(destination)
    return len(payload)


def merge_current(spark, cfg, frame, valid, key, batch_id, as_of, entity) -> int:
    if not valid:
        return 0
    destination = f"s3a://{cfg.minio_bucket}/silver/{entity}"
    clean = strip_strings(restrict(spark, frame, valid, key))
    clean = with_audit(clean, valid, key, batch_id, as_of)
    business = [column for column in frame.columns if not column.startswith("_") and column != "record_hash"]
    selected = business + ["record_hash", "_dq_warnings", "_batch_id", "_processed_at"]
    clean = with_hash(clean, business).select(*selected)
    if not DeltaTable.isDeltaTable(spark, destination):
        clean.coalesce(1).write.format("delta").mode("overwrite").save(destination)
        return clean.count()
    assignments = {column: f"s.{column}" for column in selected if column != key}
    DeltaTable.forPath(spark, destination).alias("t").merge(
        clean.alias("s"),
        f"t.{key} = s.{key}",
    ).whenMatchedUpdate(
        condition="t.record_hash <> s.record_hash",
        set=assignments,
    ).whenNotMatchedInsertAll().execute()
    return clean.count()


def overwrite_snapshot(spark, cfg, frame, valid, key, batch_id, as_of, entity) -> int:
    if not valid:
        return 0
    destination = f"s3a://{cfg.minio_bucket}/silver/{entity}"
    clean = strip_strings(restrict(spark, frame, valid, key))
    clean = with_audit(clean, valid, key, batch_id, as_of)
    business = [column for column in clean.columns if not column.startswith("_") or column == "_dq_warnings"]
    # Keep the natural columns plus audit fields, including rate_key when present.
    keep = [column for column in clean.columns if column in set(business) or column in {"_dq_warnings", "_batch_id", "_processed_at"}]
    (
        clean.select(*keep)
        .coalesce(1)
        .write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(destination)
    )
    return len(valid)


def write_quarantine(spark, cfg, entity: str, rows: list[dict], batch_id: str, as_of: datetime) -> None:
    destination = f"s3a://{cfg.minio_bucket}/quarantine/records"
    key = PRIMARY_KEYS[entity]
    if DeltaTable.isDeltaTable(spark, destination):
        DeltaTable.forPath(spark, destination).delete(
            f"entity_name = '{entity}' AND _batch_id = '{batch_id}'"
        )
    if not rows:
        return
    payload = [
        (
            entity,
            "" if row.get(key) is None else str(row.get(key)),
            ",".join(row.get("_violations") or []),
            json.dumps(row, default=str),
            batch_id,
            as_of,
        )
        for row in rows
    ]
    schema = StructType(
        [
            StructField("entity_name", StringType(), False),
            StructField("business_key", StringType(), True),
            StructField("violations", StringType(), False),
            StructField("payload", StringType(), False),
            StructField("_batch_id", StringType(), False),
            StructField("_processed_at", TimestampType(), False),
        ]
    )
    frame = spark.createDataFrame(payload, schema)
    frame.coalesce(1).write.format("delta").mode("append").save(destination)


def strip_strings(frame):
    """CHAR columns arrive space-padded from JDBC. Accepted-value tests need the trim."""
    for name, dtype in frame.dtypes:
        if dtype == "string":
            frame = frame.withColumn(name, F.trim(F.col(name)))
    return frame


def dedupe(frame, key: str):
    order = F.col("updated_at").desc() if "updated_at" in frame.columns else F.col("_ingested_at").desc()
    window = Window.partitionBy(key).orderBy(order)
    return frame.withColumn("_rn", F.row_number().over(window)).filter(F.col("_rn") == 1).drop("_rn")


def restrict(spark, frame, valid: list[dict], key: str):
    """Keep original key types. The join key is a string copy."""
    ids = list({str(row[key]) for row in valid if row.get(key) is not None})
    if not ids:
        return frame.limit(0)
    id_frame = spark.createDataFrame([(value,) for value in ids], "join_key string")
    left = frame.withColumn("join_key", F.col(key).cast("string"))
    return left.join(id_frame, "join_key", "inner").drop("join_key")


def with_audit(frame, valid: list[dict], key: str, batch_id: str, as_of: datetime):
    warnings = [
        (str(row[key]), row.get("_dq_warnings") or "")
        for row in valid
        if row.get(key) is not None
    ]
    warn = frame.sparkSession.createDataFrame(warnings, "join_key string, _dq_warnings string")
    enriched = frame.drop("_dq_warnings") if "_dq_warnings" in frame.columns else frame
    enriched = enriched.withColumn("join_key", F.col(key).cast("string"))
    enriched = enriched.join(warn, "join_key", "left").drop("join_key")
    return (
        enriched.withColumn("_batch_id", F.lit(batch_id))
        .withColumn("_processed_at", F.lit(as_of).cast("timestamp"))
        .withColumn("_dq_warnings", F.coalesce(F.col("_dq_warnings"), F.lit("")))
    )


def with_hash(frame, columns: list[str]):
    parts = [F.coalesce(F.col(column).cast("string"), F.lit("")) for column in columns]
    return frame.withColumn("record_hash", F.sha2(F.concat_ws("|", *parts), 256))


def project_customer(row: dict, batch_id: str, as_of: datetime) -> tuple:
    def text(name: str):
        value = row.get(name)
        return None if value is None else str(value)

    return (
        row["customer_sk"],
        int(row["customer_id"]),
        text("customer_number"),
        text("first_name"),
        text("last_name"),
        text("email"),
        text("phone"),
        as_date(row.get("date_of_birth")),
        text("gender"),
        text("address_line"),
        text("city"),
        text("state"),
        text("postal_code"),
        text("country_code"),
        text("customer_segment"),
        text("risk_rating"),
        text("kyc_status"),
        text("onboarding_channel"),
        as_timestamp(row.get("created_at")),
        as_timestamp(row.get("updated_at")),
        row["record_hash"],
        as_timestamp(row.get("effective_from")),
        as_timestamp(row.get("effective_to") or OPEN_END),
        True,
        row.get("_dq_warnings") or "",
        batch_id,
        as_of,
    )


def clean_row(row: dict) -> dict:
    cleaned = {}
    for key, value in row.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    return cleaned


def as_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def as_timestamp(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0)
    parsed = datetime.fromisoformat(str(value).replace("Z", ""))
    return parsed.replace(tzinfo=None, microsecond=0)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        from datetime import timezone

        return value.replace(tzinfo=timezone.utc)
    return value


if __name__ == "__main__":
    main()
