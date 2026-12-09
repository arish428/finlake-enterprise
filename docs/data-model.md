# Data model

FinLake is a European retail and SME bank. The source system is a small core-banking schema. The warehouse is a star around the posted transaction.

## Source (`finlake_oltp`)

| Table | Grain | Incremental column |
| --- | --- | --- |
| branches | one branch | `updated_at` |
| products | one product | `updated_at` |
| customers | one customer | `updated_at` |
| accounts | one account | `updated_at` |
| cards | one card | `updated_at` |
| loans | one loan | `updated_at` |
| transactions | one movement | `updated_at` |
| exchange_rates | one currency per day | full file snapshot |
| merchant_categories | one MCC | full file snapshot |

Amounts are signed. Money in is positive. Money out is negative. Planted bad rows (null account, zero amount, unknown currency or type, illegal country or segment) are part of the source so the quality step has something to catch.

`ops.simulation_clock` stores the business date the generator has reached. The first run builds 1 July 2024 through 30 June 2025. Each later run advances one day.

## Lake

| Path | Contents |
| --- | --- |
| `s3://finlake/landing/` | CSV drops |
| `s3://finlake/bronze/` | raw Delta, plus `_batch_id` and `_ingested_at` |
| `s3://finlake/silver/customers` | SCD2 history |
| `s3://finlake/silver/*` | current entities and the transaction upsert |
| `s3://finlake/quarantine/records` | critical failures |
| `s3://finlake/reverse-etl/crm/` | high-risk customer file |

## Warehouse (`finlake_dwh`)

| Schema | Owner | Contents |
| --- | --- | --- |
| silver | Spark publish | replica of the Delta silver tables, plus quarantine |
| staging, intermediate | dbt views | typed, EUR-converted transactions |
| reference | dbt seeds | channel and transaction-type descriptions |
| gold | dbt tables | dimensions, facts, marts |
| meta | platform | watermarks, batch log, DQ scorecard |

### Gold facts and marts

- `dim_customer` keeps every SCD2 version. `customer_sk` is unique. `customer_id` is not.
- `dim_account` is the current account. `account_sk` is an md5 of `account_id`.
- `fact_transaction` is one row per transaction. `customer_sk` is the version effective at `posted_at`.
- `fact_loan` is the current loan exposure.
- `mart_daily_kpi` is the daily activity strip.
- `mart_customer_360` is the current customer, with 90-day spend measured from the latest posting date in the fact, not from the wall clock.
- `mart_branch_performance` pre-aggregates balances, 30-day volume, and loan exposure so the branch grain does not fan out.
- `mart_channel_mix`, `mart_risk_distribution`, `mart_dq_scorecard`, and `mart_customer_features` are the serving and feature surfaces.

`mart_customer_features.high_risk_flag` is a label column for a later risk model. The platform stops at the feature table.
