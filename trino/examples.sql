-- Federated examples. Run with:
--   docker compose exec finlake-trino trino --server http://localhost:8080 --user finlake

-- Lake: current customers conformed in Delta on MinIO.
SELECT customer_id, city, customer_segment, risk_rating, effective_from
FROM lake.silver.customers
WHERE is_current
LIMIT 20;

-- Warehouse: dbt gold mart served to Superset.
SELECT business_date, txn_count, volume_eur, active_customers
FROM warehouse.gold.mart_daily_kpi
ORDER BY business_date DESC
LIMIT 30;

-- Source system, still in the OLTP database.
SELECT count(*) AS source_customers
FROM oltp.public.customers;

-- Quarantine from the latest batch.
SELECT entity_name, business_key, violations
FROM lake.quarantine.records
LIMIT 50;
