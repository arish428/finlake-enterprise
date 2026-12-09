-- Runs once, on an empty Postgres volume, via docker-entrypoint-initdb.d.
-- POSTGRES_DB already creates finlake_oltp before this script, and psql
-- stops the whole file on the first error, so every CREATE is conditional.

SELECT 'CREATE DATABASE finlake_oltp'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'finlake_oltp')\gexec

SELECT 'CREATE DATABASE finlake_dwh'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'finlake_dwh')\gexec

SELECT 'CREATE DATABASE airflow'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'airflow')\gexec

SELECT 'CREATE DATABASE superset'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'superset')\gexec

\connect finlake_dwh

CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS intermediate;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS reference;
CREATE SCHEMA IF NOT EXISTS meta;

CREATE TABLE IF NOT EXISTS meta.watermarks (
    source_system   TEXT NOT NULL,
    entity_name     TEXT NOT NULL,
    watermark_ts    TIMESTAMPTZ NOT NULL,
    last_batch_id   TEXT NOT NULL,
    rows_read       BIGINT NOT NULL DEFAULT 0,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_system, entity_name)
);

CREATE TABLE IF NOT EXISTS meta.batch_runs (
    batch_id      TEXT NOT NULL,
    pipeline_name TEXT NOT NULL,
    step_name     TEXT NOT NULL,
    status        TEXT NOT NULL,
    rows_written  BIGINT,
    started_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at   TIMESTAMPTZ,
    details       TEXT,
    PRIMARY KEY (batch_id, step_name)
);

CREATE TABLE IF NOT EXISTS meta.dq_results (
    batch_id     TEXT NOT NULL,
    entity_name  TEXT NOT NULL,
    rule_name    TEXT NOT NULL,
    severity     TEXT NOT NULL,
    failed_rows  BIGINT NOT NULL,
    passed_rows  BIGINT NOT NULL,
    checked_at   TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (batch_id, entity_name, rule_name)
);

CREATE TABLE IF NOT EXISTS meta.step_log (
    batch_id     TEXT NOT NULL,
    step_name    TEXT NOT NULL,
    message      TEXT NOT NULL,
    logged_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
