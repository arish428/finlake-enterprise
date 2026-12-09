"""Daily FinLake lakehouse DAG.

The scheduler uses the host Docker engine to run the Spark and tools
containers that are already on the Compose network. A batch id is the Airflow
logical date, so a retry of a failed Spark or dbt task reuses the same id.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

BATCH_ENV = (
    "-e FINLAKE_BATCH_ID='{{ ts_nodash }}' "
    "-e FINLAKE_AS_OF='{{ ts }}'"
)


def tool(task_id: str, command: str, retries: int = 1) -> BashOperator:
    return BashOperator(
        task_id=task_id,
        retries=retries,
        bash_command=f"docker exec {BATCH_ENV} finlake-tools {command}",
    )


def spark(task_id: str, job: str) -> BashOperator:
    submit = (
        "/opt/spark/bin/spark-submit --master 'local[*]' --driver-memory ${SPARK_DRIVER_MEMORY:-2g} "
        f"/opt/finlake/src/finlake/spark_jobs/{job}"
    )
    return BashOperator(
        task_id=task_id,
        bash_command=(
            f"docker exec {BATCH_ENV} -e PYTHONPATH=/opt/finlake/src finlake-spark {submit}"
        ),
    )


with DAG(
    dag_id="finlake_daily_lakehouse",
    description="Generate, land, conform, model, and publish the FinLake lakehouse",
    start_date=datetime(2026, 1, 1),
    schedule="0 2 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "finlake",
        "retries": 1,
        "retry_delay": timedelta(minutes=2),
    },
    tags=["finlake", "lakehouse", "dbt"],
) as dag:
    generate = tool("generate_source", "python -m finlake.generate --mode auto", retries=0)
    bronze = spark("bronze_ingest", "bronze_ingest.py")
    silver = spark("silver_transform", "silver_transform.py")
    publish = spark("publish_warehouse", "publish_warehouse.py")
    dbt_build = tool(
        "dbt_build",
        "dbt build --project-dir /opt/dbt/finlake --profiles-dir /opt/dbt --target dev",
    )
    register = tool("register_trino", "python -m finlake.serve.register_trino")
    reverse_etl = tool("reverse_etl_high_risk", "python -m finlake.serve.reverse_etl")

    generate >> bronze >> silver >> publish >> dbt_build >> reverse_etl
    silver >> register


with DAG(
    dag_id="finlake_superset_bootstrap",
    description="Create the Superset warehouse connection and executive dashboard",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
    tags=["finlake", "superset"],
) as superset_dag:
    BashOperator(
        task_id="bootstrap_dashboard",
        bash_command=(
            "docker exec -e SUPERSET_URL=http://superset:8088 "
            "finlake-tools python -m finlake.serve.bootstrap_superset"
        ),
    )
