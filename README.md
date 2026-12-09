# FinLake Enterprise

A local medallion lakehouse for a European retail and SME bank. PostgreSQL is the core-banking source. PySpark lands and conforms data as Delta tables on MinIO. dbt builds the dimensional warehouse. Airflow runs the batch, Trino queries the lake and the warehouse, and Superset serves the gold marts.

The project is sized for a laptop and for a data-engineering portfolio: real incremental loads, SCD Type 1 and Type 2, a quality gate, and tests. It is not a managed Databricks workspace.

## Architecture

```mermaid
flowchart LR
  subgraph collect [Collecte]
    OLTP[(PostgreSQL OLTP)]
    CSV[CSV landing files]
  end
  subgraph load [Chargement]
    AF[Airflow]
    SP[PySpark]
  end
  subgraph lake [MinIO Delta]
    BR[Bronze raw]
    SV[Silver conformed]
    Q[Quarantine]
  end
  subgraph serve [Exploitation]
    PG[(PostgreSQL warehouse)]
    DBT[dbt gold]
    TR[Trino]
    BI[Superset]
    CRM[Reverse ETL file]
  end
  OLTP --> AF
  CSV --> AF
  AF --> SP
  SP --> BR --> SV
  SP --> Q
  SV --> PG
  PG --> DBT --> BI
  DBT --> CRM
  SV --> TR
  PG --> TR
```

| Stage | What happens | Where it lives |
| --- | --- | --- |
| Collecte | Seeded history, then one new business day per run. Faker fills the OLTP. FX and MCC files land in MinIO. | `finlake_oltp`, `s3://finlake/landing` |
| Chargement | Watermark extract from PostgreSQL. Snapshot load for reference files. | Airflow, `bronze_ingest.py` |
| Bronze | Append-only Delta for changing entities. | `s3://finlake/bronze` |
| Silver | Dedupe, critical-row quarantine, customer SCD2, SCD1 merge for everything else. | `s3://finlake/silver` |
| Gold | Staging views, star schema, incremental fact, marts, dbt tests. | `finlake_dwh.gold` |
| Exploitation | Superset dashboard, Trino SQL, high-risk customer file for a CRM. | ports below |

Design trade-offs are written up in [docs/design-notes.md](docs/design-notes.md). The tables are in [docs/data-model.md](docs/data-model.md).

## Stack

| Concern | Tool |
| --- | --- |
| Language | Python, SQL |
| Generation | Faker |
| Source and warehouse | PostgreSQL 16 |
| Object storage | MinIO |
| Processing | Apache Spark 3.5, PySpark |
| Lakehouse | Delta Lake 3.2 |
| Orchestration | Apache Airflow 2.10 |
| Transformation | dbt Core, dbt-postgres |
| Query engine | Trino 476 |
| BI | Apache Superset 4.1 |
| Runtime | Docker Compose |
| Tests | pytest, dbt tests |

## Quickstart

Docker Desktop needs about 8 GB of memory for this stack, 12 GB if Superset and Trino stay up together. The first build downloads Spark and the service images.

```powershell
cd "C:\Project 01 FinLake Enterprise - Modern Lakehouse Platform"
.\scripts\run_pipeline.ps1
```

On macOS or Linux:

```bash
./scripts/run_pipeline.sh
```

The script builds the stack, loads the initial history, runs bronze, silver, dbt, Trino registration, and reverse ETL, then tries to publish the Superset dashboard. A second run advances the simulation clock by one business day and exercises the incremental and SCD paths.

Defaults are in `.env.example`. Compose uses those defaults when `.env` is absent. The demo password is `finlake` for Postgres and `finlakeadmin` for MinIO. The Trino catalogs are pinned to those demo values.

| Service | URL | Login |
| --- | --- | --- |
| Airflow | http://localhost:8080 | admin / admin |
| Superset | http://localhost:8088 | admin / admin |
| MinIO console | http://localhost:9001 | finlake / finlakeadmin |
| Trino | http://localhost:8082 | user `finlake` |
| Postgres | localhost:5432 | finlake / finlake, databases `finlake_oltp` and `finlake_dwh` |

Sample Trino SQL is in [trino/examples.sql](trino/examples.sql).

```bash
docker compose exec finlake-trino trino --server http://localhost:8080 --user finlake
```

## Orchestration

`scripts/run_pipeline.ps1` is the reliable way to run a batch: it calls the containers from the host.

Airflow runs the same steps. The scheduler container talks to the host Docker engine and executes `docker exec` against `finlake-spark` and `finlake-tools`.

- `finlake_daily_lakehouse` is scheduled at 02:00. Trigger it for a new business day. Do not trigger it in the same breath as the script, or the source clock advances twice.
- `finlake_superset_bootstrap` is manual. The script already attempts this step.

Generate is the only step that is not a safe retry after a successful commit. Spark merges, dbt's delete-and-insert, and the Trino register step are safe to run again on the same batch id.

## What a batch does

1. **Generate.** Initial mode builds about 1,500 customers, their accounts, cards, loans, and a year of transactions, plus a few rows that are supposed to fail quality. Incremental mode changes segments, cities, and risk (SCD2), marks accounts dormant and cards blocked (SCD1), and posts a new day's transactions.
2. **Bronze.** JDBC extract from the watermark, or a full CSV snapshot, written as Delta.
3. **Silver.** Deduplicate, score every rule, quarantine critical failures, merge the rest.
4. **Publish.** Replace `finlake_dwh.silver` from Delta.
5. **dbt build.** Seeds, views, dimensions, the incremental fact, marts, and tests.
6. **Register.** Expose the Delta tables in Trino's `lake` catalog.
7. **Reverse ETL.** Write current high-risk customers to `s3://finlake/reverse-etl/crm/`.

## Tests

Unit tests cover the SCD classifier, the quality rules, the watermark SQL, and the FX curve. They do not need Docker.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

dbt tests run inside `dbt build` and check uniqueness, accepted values, relationships, one current customer version, fact grain, customer-key coverage, and that quarantined transactions are absent from the fact.

## Layout

```text
dags/                 Airflow DAGs
dbt/finlake/          staging, marts, seeds, tests
docs/                 model and design notes
infra/                Dockerfiles and service config
scripts/run_pipeline  one-batch entrypoint
src/finlake/generate  OLTP and landing files
src/finlake/quality   rules and SCD classification
src/finlake/spark_jobs
src/finlake/serve     Trino, reverse ETL, Superset
tests/
```

## CV bullets

- Built FinLake, a medallion lakehouse for a retail bank: PySpark lands PostgreSQL and CSV sources as Delta tables on MinIO, and dbt models the Postgres warehouse.
- Implemented watermark extracts with an inclusive boundary, idempotent Delta merges, SCD Type 2 customer history, and SCD Type 1 account state.
- Added a quality gate that quarantines critical rows, records a scorecard, and blocks a batch when a critical rule fails more than a quarter of the input. dbt tests protect the gold grain.
- Orchestrated the batch with Airflow and served it through Trino, Superset, and a reverse-ETL extract of high-risk customers.

## Troubleshooting

- **Port 5432 or 8080 is already taken.** Stop the local service or change the host port in `docker-compose.yml`.
- **`pull access denied` for `minio/minio` or `minio/mc`.** Those Docker Hub repositories were removed. Compose uses `pgsty/silo` and `pgsty/mc`, which speak the same API.
- **Spark cannot reach MinIO.** The bucket is created by `minio-init`. Jobs use path-style access and `http://minio:9000` from inside the network.
- **dbt cannot see `silver.customers`.** The publish step has not run, or it ran before silver existed. Re-run from bronze onward. Initial generation clears watermarks so the rebuilt source is extracted again.
- **A second `dbt build` fails on a dependent view.** Publish drops and recreates the silver tables. `dbt build` recreates the views immediately afterwards. Run those two steps in that order.
- **Trino cannot see a table.** `python -m finlake.serve.register_trino` from `finlake-tools` registers the Delta locations. The file metastore is inside the Trino container and is recreated when the container is recreated.
- **Airflow tasks fail with a Docker socket error.** Use `scripts/run_pipeline.ps1`. The DAG needs the scheduler to be root with `/var/run/docker.sock` mounted, which Docker Desktop provides.
- **Superset has no charts.** Open http://localhost:8088, add database `postgresql+psycopg2://finlake:finlake@postgres:5432/finlake_dwh`, and explore the `gold` schema. Then rerun `python -m finlake.serve.bootstrap_superset` inside `finlake-tools`.
- **Reset the demo.** `docker compose down -v` deletes Postgres, MinIO, and the landing volume. The next pipeline run rebuilds the seeded history.
