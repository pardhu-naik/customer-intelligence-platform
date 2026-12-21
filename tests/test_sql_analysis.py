"""Tests validating Phase 2 SQL analysis files structurally and against PostgreSQL."""

from pathlib import Path

import psycopg
import pytest

from src.common.config import REPO_ROOT, get_settings
from src.common.db import get_connection

SQL_DIR = REPO_ROOT / "sql" / "analysis"

EXPECTED_QUERIES: dict[str, list[str]] = {
    "01_monthly_revenue_growth.sql": [
        "purchase_month",
        "order_count",
        "orders_with_items",
        "revenue",
        "freight_value",
        "gross_revenue",
        "prev_month_revenue",
        "mom_revenue_growth_pct",
    ],
    "02_aov_and_items_over_time.sql": [
        "purchase_month",
        "order_count",
        "aov",
        "gross_aov",
        "avg_freight_per_order",
        "avg_items_per_order",
    ],
    "03_late_delivery_rate_monthly.sql": [
        "purchase_month",
        "delivered_orders",
        "late_orders",
        "late_rate_pct",
        "avg_days_vs_estimate",
    ],
    "04_late_delivery_by_seller_and_state.sql": [
        "seller_id",
        "seller_state",
        "delivered_orders",
        "late_orders",
        "seller_late_rate_pct",
        "state_delivered_orders",
        "state_late_rate_pct",
        "diff_vs_state_pp",
    ],
    "05_late_delivery_review_score.sql": [
        "delivery_status",
        "reviewed_orders",
        "order_share_pct",
        "avg_review_score",
        "median_review_score",
        "share_1_star_pct",
        "share_5_star_pct",
    ],
    "06_top_categories_revenue_freight.sql": [
        "category_name",
        "order_count",
        "items_sold",
        "revenue",
        "freight_value",
        "gross_revenue",
        "revenue_share_pct",
        "freight_share_of_price_pct",
    ],
    "07_repeat_purchase_rate.sql": [
        "total_unique_customers",
        "single_order_customers",
        "repeat_customers",
        "repeat_customer_rate_pct",
        "total_orders",
        "orders_from_repeat_customers",
        "repeat_order_share_pct",
        "avg_orders_per_customer",
        "max_orders_by_customer",
    ],
    "08_monthly_cohort_retention.sql": [
        "cohort_month",
        "cohort_size",
        "cohort_index",
        "active_customers",
        "retention_rate_pct",
    ],
    "09_payment_method_mix.sql": [
        "payment_type",
        "payment_rows",
        "distinct_orders",
        "total_payment_value",
        "value_share_pct",
        "avg_payment_value",
        "avg_installments",
        "max_installments",
    ],
    "10_delivery_time_by_customer_state.sql": [
        "customer_state",
        "delivered_orders",
        "p50_delivery_days",
        "p90_delivery_days",
        "avg_delivery_days",
        "late_rate_pct",
    ],
}


def _db_available() -> bool:
    """Return True if PostgreSQL is reachable with a short timeout."""
    cfg = get_settings()
    try:
        with psycopg.connect(f"{cfg.dsn} connect_timeout=2"):
            return True
    except psycopg.OperationalError:
        return False


DB_AVAILABLE = _db_available()


@pytest.mark.parametrize("filename", sorted(EXPECTED_QUERIES))
def test_sql_file_exists_with_header_comment(filename: str) -> None:
    """Each SQL file must exist and start with a question and filter header comment."""
    path: Path = SQL_DIR / filename
    assert path.is_file()
    content = path.read_text(encoding="utf-8")
    assert content.startswith("-- Question:")
    assert "-- Filters:" in content


@pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL is not reachable in this environment")
@pytest.mark.parametrize("filename,expected_cols", sorted(EXPECTED_QUERIES.items()))
def test_sql_query_executes_with_expected_columns(
    filename: str,
    expected_cols: list[str],
) -> None:
    """Each SQL query must execute cleanly against PostgreSQL and return expected columns."""
    query = (SQL_DIR / filename).read_text(encoding="utf-8")
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(query)
        actual_cols = [desc.name for desc in cur.description]
        rows = cur.fetchall()
    assert actual_cols == expected_cols
    assert len(rows) > 0
