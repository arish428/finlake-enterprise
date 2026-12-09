"""Push a high-risk customer extract from the gold mart back to the lake.

This is the operational hand-off in the architecture diagram: the warehouse
publishes a file the CRM can collect, instead of the CRM reading the warehouse.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path

from minio import Minio

from finlake.config import batch_context, settings
from finlake.db import connect
from finlake.generate.build import data_dir

logger = logging.getLogger("finlake.reverse_etl")

QUERY = """
SELECT
    customer_id,
    customer_number,
    full_name,
    city,
    country_code,
    customer_segment,
    risk_rating,
    account_count,
    total_balance_eur,
    spend_90d_eur,
    loan_outstanding_eur
FROM gold.mart_customer_360
WHERE risk_rating = 'HIGH'
ORDER BY total_balance_eur DESC NULLS LAST
"""


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = settings()
    batch_id, _as_of = batch_context()
    with connect(cfg.dwh_db, cfg) as conn:
        with conn.cursor() as cur:
            cur.execute(QUERY)
            header = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
    path = Path(data_dir()) / "high_risk_customers.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    client = Minio(
        cfg.minio_endpoint,
        access_key=cfg.minio_access_key,
        secret_key=cfg.minio_secret_key,
        secure=cfg.minio_secure,
    )
    key = f"reverse-etl/crm/high_risk_customers/batch_id={batch_id}/customers.csv"
    client.fput_object(cfg.minio_bucket, key, str(path), content_type="text/csv")
    logger.info("Reverse ETL wrote %s high-risk customers to s3://%s/%s", len(rows), cfg.minio_bucket, key)


if __name__ == "__main__":
    main()
