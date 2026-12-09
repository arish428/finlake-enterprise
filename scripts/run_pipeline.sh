#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BATCH="$(date -u +%Y%m%dT%H%M%S)"
AS_OF="$(date -u +%Y-%m-%dT%H:%M:%S)"
echo "FinLake batch ${BATCH} at ${AS_OF}"

for try in 1 2 3; do
  if docker compose up -d --build; then
    break
  fi
  if [ "$try" -eq 3 ]; then
    echo "docker compose up failed" >&2
    exit 1
  fi
  echo "docker compose up failed (attempt ${try} of 3). Retrying in 20 seconds." >&2
  sleep 20
done

for _ in $(seq 1 40); do
  if docker compose exec -T tools python -c "import socket; socket.create_connection(('postgres', 5432), 5); socket.create_connection(('minio', 9000), 5)"; then
    break
  fi
  sleep 5
done

run() {
  echo
  echo "==> $1"
  shift
  "$@"
}

TOOL=(docker compose exec -T -e "FINLAKE_BATCH_ID=${BATCH}" -e "FINLAKE_AS_OF=${AS_OF}" tools)
SPARK=(docker compose exec -T -e "FINLAKE_BATCH_ID=${BATCH}" -e "FINLAKE_AS_OF=${AS_OF}" -e PYTHONPATH=/opt/finlake/src spark /opt/spark/bin/spark-submit --master "local[*]" --driver-memory 2g)

run "generate source" "${TOOL[@]}" python -m finlake.generate --mode auto
run "bronze ingest" "${SPARK[@]}" /opt/finlake/src/finlake/spark_jobs/bronze_ingest.py
run "silver transform" "${SPARK[@]}" /opt/finlake/src/finlake/spark_jobs/silver_transform.py
run "publish warehouse" "${SPARK[@]}" /opt/finlake/src/finlake/spark_jobs/publish_warehouse.py
run "dbt build" "${TOOL[@]}" dbt build --project-dir /opt/dbt/finlake --profiles-dir /opt/dbt --target dev
run "register trino" "${TOOL[@]}" python -m finlake.serve.register_trino
run "reverse ETL" "${TOOL[@]}" python -m finlake.serve.reverse_etl

echo
echo "==> Superset dashboard"
if ! docker compose exec -T -e SUPERSET_URL=http://superset:8088 tools python -m finlake.serve.bootstrap_superset; then
  echo "Superset bootstrap did not finish. Open http://localhost:8088 (admin/admin). The warehouse load succeeded."
fi

echo
echo "Batch ${BATCH} finished."
echo "Airflow    http://localhost:8080   admin / admin"
echo "Superset   http://localhost:8088   admin / admin"
echo "MinIO      http://localhost:9001   finlake / finlakeadmin"
echo "Trino      http://localhost:8082   user finlake"
