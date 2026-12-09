# Design notes

These are the choices worth defending in a data-engineering interview.

## Why Spark stops at silver and dbt owns gold

PySpark and Delta are a good fit for landing files, JDBC extracts, deduplication, quarantine, and merge-heavy history. dbt is a better fit for the dimensional contract: models are reviewed as SQL, tests live next to them, and the warehouse is what Superset and reverse ETL read.

Silver is still copied into Postgres. dbt-postgres is predictable on a laptop, and it matches the serving pattern in the reference architecture: MinIO holds the lake, PostgreSQL holds the warehouse. Trino reads both, so a gold mart and a Delta table can be joined without another copy.

## Incremental extracts

Each OLTP table has `updated_at`. The watermark is stored in `meta.watermarks`. The next extract uses `updated_at >= watermark`, not `>`. A row committed with the same timestamp as the previous maximum is read again. Silver merges are idempotent, so the overlap does not create a second transaction or a second customer version.

Reference files are different on purpose. Exchange rates and merchant categories are full snapshots, small enough to replace the bronze table on every run.

Rebuilding the OLTP with `--mode initial` deletes the watermarks. Otherwise a rebuilt source with the same timestamps would look like it had nothing new.

## SCD Type 2 and Type 1

Customers are Type 2. The tracked attributes are identity and address, segment, risk, and KYC. `updated_at` is not tracked. Touching a row without an attribute change must not open a version.

The first version is effective from midnight on `created_at`. Transactions on the onboarding day are then inside the version. A later change is effective from the source `updated_at`, not from the time the batch happened to run. Re-running the same extract produces the same surrogate key and the same hash, so it does not append another version.

Accounts, cards, loans, and transactions are Type 1. The current image is merged on the business key, and the row is rewritten only when the hash changes. Facts therefore show the account's current branch. Customer segment on a fact is the segment that was effective at `posted_at`, because the fact joins the customer dimension on the effective window.

## Quality gate

Rules are one list, interpreted in Python and applied to each bronze batch. Critical failures (null keys, illegal currency, zero amount, unknown type) go to `quarantine/records` and never enter a conformed table. Warnings (a broken email) stay on the row and are counted in `meta.dq_results`.

The task fails only when the batch is empty of valid rows, or when the worst critical rule fails more than 25% of the deduplicated input. A handful of planted bad rows is a demonstration, not an incident.

## Idempotency

- Source generation of the initial history is seeded. `--mode initial` truncates and rebuilds the same book.
- Incremental generation is not idempotent. It is the simulated core-banking day, and it commits in one transaction.
- Bronze may append the same change twice. Silver deduplicates on the business key and merges.
- dbt facts use `delete+insert` on `transaction_id` with a two-day lookback.
- Trino registration unregisters and registers the same locations, so a second run does not duplicate the catalog entry.
- The warehouse publish swaps `silver.load_*` over the live table. dbt then rebuilds the views that the swap dropped.

## What this is not

Deletion vectors, liquid clustering, and Unity Catalog are Databricks features and are not required to show the lakehouse pattern. The Delta tables here use a writer protocol Trino 476 can register. The Trino metastore is file-based because a single-node demo does not need Hive.
