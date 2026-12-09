"""Runtime settings shared by the generator, Spark jobs, and serving tasks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Settings:
    postgres_host: str
    postgres_port: int
    postgres_user: str
    postgres_password: str
    oltp_db: str
    dwh_db: str
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str
    minio_secure: bool
    spark_driver_memory: str
    dq_critical_fail_ratio: float

    @property
    def minio_s3a_endpoint(self) -> str:
        scheme = "https" if self.minio_secure else "http"
        return f"{scheme}://{self.minio_endpoint}"

    def jdbc_url(self, database: str) -> str:
        return (
            f"jdbc:postgresql://{self.postgres_host}:{self.postgres_port}/{database}"
        )


def _endpoint(raw: str) -> str:
    value = raw.strip().rstrip("/")
    for prefix in ("https://", "http://"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
    return value


def settings() -> Settings:
    secure = os.getenv("MINIO_SECURE", "false").lower() in {"1", "true", "yes"}
    return Settings(
        postgres_host=os.getenv("POSTGRES_HOST", "postgres"),
        postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
        postgres_user=os.getenv("POSTGRES_USER", "finlake"),
        postgres_password=os.getenv("POSTGRES_PASSWORD", "finlake"),
        oltp_db=os.getenv("OLTP_DB", "finlake_oltp"),
        dwh_db=os.getenv("DWH_DB", "finlake_dwh"),
        minio_endpoint=_endpoint(os.getenv("MINIO_ENDPOINT", "minio:9000")),
        minio_access_key=os.getenv("MINIO_ACCESS_KEY", os.getenv("MINIO_ROOT_USER", "finlake")),
        minio_secret_key=os.getenv(
            "MINIO_SECRET_KEY", os.getenv("MINIO_ROOT_PASSWORD", "finlakeadmin")
        ),
        minio_bucket=os.getenv("MINIO_BUCKET", "finlake"),
        minio_secure=secure,
        spark_driver_memory=os.getenv("SPARK_DRIVER_MEMORY", "2g"),
        dq_critical_fail_ratio=float(os.getenv("FINLAKE_DQ_CRITICAL_FAIL_RATIO", "0.25")),
    )


def batch_context() -> tuple[str, datetime]:
    """Batch id and processing timestamp shared by every step of one run."""
    batch_id = os.getenv("FINLAKE_BATCH_ID") or datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S"
    )
    raw = os.getenv("FINLAKE_AS_OF")
    if raw:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return batch_id, parsed.replace(microsecond=0)
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    return batch_id, now
