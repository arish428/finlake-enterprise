"""Create the FinLake warehouse connection, datasets, and an executive dashboard.

The Superset REST shapes move between releases. Datasets are the durable
part: if chart creation fails, the gold tables are still one click from a chart.
"""

from __future__ import annotations

import http.cookiejar
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request

logger = logging.getLogger("finlake.superset")
_cookies = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cookies))
_csrf_token: str | None = None

DATASETS = (
    ("gold", "mart_daily_kpi"),
    ("gold", "mart_branch_performance"),
    ("gold", "mart_channel_mix"),
    ("gold", "mart_customer_360"),
    ("gold", "mart_risk_distribution"),
    ("gold", "mart_dq_scorecard"),
    ("gold", "fact_transaction"),
)

CHARTS = (
    ("Daily activity", "mart_daily_kpi", ["business_date", "txn_count", "volume_eur", "inflow_eur", "outflow_eur", "fee_eur", "active_customers"]),
    ("Branch performance", "mart_branch_performance", ["branch_name", "city", "country_code", "account_count", "total_balance_eur", "txn_volume_30d_eur", "loan_outstanding_eur"]),
    ("Channel mix", "mart_channel_mix", ["year_month", "channel", "txn_count", "volume_eur"]),
    ("Customer 360", "mart_customer_360", ["full_name", "city", "customer_segment", "risk_rating", "total_balance_eur", "spend_90d_eur", "loan_outstanding_eur"]),
    ("Risk distribution", "mart_risk_distribution", ["risk_rating", "customer_segment", "customers", "total_balance_eur"]),
    ("Quality scorecard", "mart_dq_scorecard", ["batch_id", "entity_name", "rule_name", "severity", "failed_rows", "passed_rows", "pass_rate"]),
)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    base = os.getenv("SUPERSET_URL", "http://superset:8088").rstrip("/")
    username = os.getenv("SUPERSET_ADMIN_USER", "admin")
    password = os.getenv("SUPERSET_ADMIN_PASSWORD", "admin")
    token = login(base, username, password)
    database_id = ensure_database(base, token)
    dataset_ids = {}
    for schema, table in DATASETS:
        dataset_ids[table] = ensure_dataset(base, token, database_id, schema, table)
    chart_ids = []
    for title, table, columns in CHARTS:
        if table not in dataset_ids:
            continue
        chart_ids.append(ensure_chart(base, token, title, dataset_ids[table], columns))
    dashboard_id = ensure_dashboard(base, token, chart_ids)
    logger.info("Superset dashboard id %s is ready at %s", dashboard_id, base)


def login(base: str, username: str, password: str) -> str:
    payload = {"username": username, "password": password, "provider": "db", "refresh": True}
    last_error: Exception | None = None
    for attempt in range(1, 13):
        try:
            body = request(base, "POST", "/api/v1/security/login", payload, token=None)
            return body["access_token"]
        except Exception as exc:  # noqa: BLE001 - Superset init can lag the web server
            last_error = exc
            logger.info("Waiting for Superset (%s/12): %s", attempt, exc)
            time.sleep(5)
    raise RuntimeError(f"Superset login failed: {last_error}")


def ensure_database(base: str, token: str) -> int:
    existing = request(base, "GET", "/api/v1/database/?q=(page_size:100)", None, token)
    for item in existing.get("result", []):
        if item.get("database_name") == "FinLake Warehouse":
            return int(item["id"])
    user = os.getenv("POSTGRES_USER", "finlake")
    password = os.getenv("POSTGRES_PASSWORD", "finlake")
    host = os.getenv("POSTGRES_HOST", "postgres")
    created = request(
        base,
        "POST",
        "/api/v1/database/",
        {
            "database_name": "FinLake Warehouse",
            "sqlalchemy_uri": f"postgresql+psycopg2://{user}:{password}@{host}:5432/finlake_dwh",
            "expose_in_sqllab": True,
            "allow_run_async": True,
            "allow_ctas": False,
            "allow_cvas": False,
            "allow_dml": False,
        },
        token,
    )
    return int(created["id"])


def ensure_dataset(base: str, token: str, database_id: int, schema: str, table: str) -> int:
    existing = request(base, "GET", "/api/v1/dataset/?q=(page_size:200)", None, token)
    for item in existing.get("result", []):
        if item.get("table_name") == table and item.get("schema") == schema:
            return int(item["id"])
    created = request(
        base,
        "POST",
        "/api/v1/dataset/",
        {"database": database_id, "schema": schema, "table_name": table},
        token,
    )
    dataset_id = int(created["id"])
    request(base, "PUT", f"/api/v1/dataset/{dataset_id}/refresh", {}, token)
    return dataset_id


def ensure_chart(base: str, token: str, title: str, dataset_id: int, columns: list[str]) -> int:
    existing = request(base, "GET", "/api/v1/chart/?q=(page_size:200)", None, token)
    for item in existing.get("result", []):
        if item.get("slice_name") == title:
            return int(item["id"])
    params = {
        "viz_type": "table",
        "query_mode": "raw",
        "all_columns": columns,
        "row_limit": 200,
        "include_search": True,
    }
    created = request(
        base,
        "POST",
        "/api/v1/chart/",
        {
            "slice_name": title,
            "viz_type": "table",
            "datasource_id": dataset_id,
            "datasource_type": "table",
            "params": json.dumps(params),
        },
        token,
    )
    return int(created["id"])


def ensure_dashboard(base: str, token: str, chart_ids: list[int]) -> int:
    title = "FinLake Executive"
    existing = request(base, "GET", "/api/v1/dashboard/?q=(page_size:100)", None, token)
    dashboard_id = None
    for item in existing.get("result", []):
        if item.get("dashboard_title") == title:
            dashboard_id = int(item["id"])
            break
    if dashboard_id is None:
        created = request(
            base,
            "POST",
            "/api/v1/dashboard/",
            {"dashboard_title": title, "published": True},
            token,
        )
        dashboard_id = int(created["id"])
    position = {"DASHBOARD_VERSION_KEY": "v2", "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]}}
    grid_children = []
    position["GRID_ID"] = {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]}
    for index, chart_id in enumerate(chart_ids):
        row_id = f"ROW-{index}"
        chart_key = f"CHART-{chart_id}"
        grid_children.append(row_id)
        position[row_id] = {
            "type": "ROW",
            "id": row_id,
            "children": [chart_key],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        position[chart_key] = {
            "type": "CHART",
            "id": chart_key,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row_id],
            "meta": {"width": 12, "height": 50, "chartId": chart_id},
        }
    position["GRID_ID"]["children"] = grid_children
    request(
        base,
        "PUT",
        f"/api/v1/dashboard/{dashboard_id}",
        {"dashboard_title": title, "published": True, "position_json": json.dumps(position)},
        token,
    )
    link_charts(dashboard_id, chart_ids)
    return dashboard_id


def link_charts(dashboard_id: int, chart_ids: list[int]) -> None:
    """Superset does not attach slices from position_json alone."""
    from finlake.db import connect

    database = os.getenv("SUPERSET_DB", "superset")
    with connect(database) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM dashboard_slices WHERE dashboard_id = %s", (dashboard_id,))
            for chart_id in chart_ids:
                cur.execute(
                    "INSERT INTO dashboard_slices (dashboard_id, slice_id) VALUES (%s, %s)",
                    (dashboard_id, chart_id),
                )
        conn.commit()


def request(base: str, method: str, path: str, payload, token: str | None):
    global _csrf_token
    if token and method not in {"GET", "HEAD"} and _csrf_token is None:
        issued = request(base, "GET", "/api/v1/security/csrf_token/", None, token)
        _csrf_token = issued["result"]
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("Referer", base + "/")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if token and method not in {"GET", "HEAD"} and _csrf_token:
        req.add_header("X-CSRFToken", _csrf_token)
    try:
        with _opener.open(req, timeout=60) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} failed ({exc.code}): {detail}") from exc
    if not raw:
        return {}
    return json.loads(raw)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - the caller prints the manual fallback
        logger.error("%s", exc)
        sys.exit(1)
