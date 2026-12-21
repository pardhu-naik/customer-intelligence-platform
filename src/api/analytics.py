"""Allowlisted runner for the Phase 2 SQL analysis queries."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.common.config import REPO_ROOT, Settings
from src.common.db import get_connection

SQL_ANALYSIS_DIR = REPO_ROOT / "sql" / "analysis"


@dataclass(frozen=True)
class AnalyticsQuerySpec:
    """Metadata describing a single allowlisted analytics query."""

    slug: str
    filename: str
    description: str
    denominator_note: str | None = None


INTEGER_COLUMNS: frozenset[str] = frozenset(
    {
        "order_count",
        "orders_with_items",
        "delivered_orders",
        "late_orders",
        "state_delivered_orders",
        "reviewed_orders",
        "items_sold",
        "total_unique_customers",
        "single_order_customers",
        "repeat_customers",
        "total_orders",
        "orders_from_repeat_customers",
        "max_orders_by_customer",
        "cohort_size",
        "cohort_index",
        "active_customers",
        "payment_rows",
        "distinct_orders",
        "max_installments",
    }
)


ANALYTICS_QUERIES: tuple[AnalyticsQuerySpec, ...] = (
    AnalyticsQuerySpec(
        slug="monthly-revenue-growth",
        filename="01_monthly_revenue_growth.sql",
        description="Monthly merchandise revenue, freight, gross revenue, orders, and MoM growth.",
    ),
    AnalyticsQuerySpec(
        slug="aov-and-items",
        filename="02_aov_and_items_over_time.sql",
        description="Monthly average order value (merchandise & gross) and items per order.",
    ),
    AnalyticsQuerySpec(
        slug="late-delivery-monthly",
        filename="03_late_delivery_rate_monthly.sql",
        description="Monthly late-delivery rate and average days vs. estimated delivery date.",
        denominator_note=(
            "Denominator: all delivered orders with a non-null delivery date "
            "(order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL)."
        ),
    ),
    AnalyticsQuerySpec(
        slug="worst-sellers",
        filename="04_late_delivery_by_seller_and_state.sql",
        description="Top 10 worst sellers (min 30 delivered orders) vs. their state late rate.",
        denominator_note=(
            "Denominator: all delivered (order_id, seller_id) pairs with a non-null delivery date."
        ),
    ),
    AnalyticsQuerySpec(
        slug="late-delivery-review-score",
        filename="05_late_delivery_review_score.sql",
        description="Review score distribution for late vs. on-time delivered orders.",
        denominator_note=(
            "Denominator: reviewed delivered orders only (subset of all delivered orders "
            "that have at least one row in order_reviews)."
        ),
    ),
    AnalyticsQuerySpec(
        slug="top-categories",
        filename="06_top_categories_revenue_freight.sql",
        description="Top 20 product categories by revenue and freight share of merchandise price.",
    ),
    AnalyticsQuerySpec(
        slug="repeat-purchase-rate",
        filename="07_repeat_purchase_rate.sql",
        description="Customer repeat-purchase rate using customer_unique_id.",
    ),
    AnalyticsQuerySpec(
        slug="cohort-retention",
        filename="08_monthly_cohort_retention.sql",
        description="Monthly customer acquisition cohort retention table.",
    ),
    AnalyticsQuerySpec(
        slug="payment-method-mix",
        filename="09_payment_method_mix.sql",
        description="Payment method mix, value share, and average installments.",
    ),
    AnalyticsQuerySpec(
        slug="delivery-time-by-state",
        filename="10_delivery_time_by_customer_state.sql",
        description="Delivery time percentiles (p50, p90), average days, and late rate by state.",
        denominator_note=(
            "Denominator: all delivered orders with a non-null delivery date "
            "(order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL)."
        ),
    ),
)

ANALYTICS_QUERY_MAP: dict[str, AnalyticsQuerySpec] = {spec.slug: spec for spec in ANALYTICS_QUERIES}


def _json_safe(column: str, value: Any) -> Any:
    """Convert PostgreSQL scalar types into JSON-serializable Python values."""
    if isinstance(value, Decimal):
        if column in INTEGER_COLUMNS and value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def execute_analytics_query(
    spec: AnalyticsQuerySpec,
    *,
    sql_dir: Path = SQL_ANALYSIS_DIR,
    settings: Settings | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Execute one allowlisted SQL file against PostgreSQL and return JSON-safe rows."""
    sql_path = sql_dir / spec.filename
    query = sql_path.read_text(encoding="utf-8")
    with get_connection(settings) as conn, conn.cursor() as cur:
        cur.execute(query)
        columns = [desc.name for desc in cur.description]
        raw_rows = cur.fetchall()
    rows = [
        {col: _json_safe(col, val) for col, val in zip(columns, row, strict=True)}
        for row in raw_rows
    ]
    return columns, rows
