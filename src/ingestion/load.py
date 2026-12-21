"""Idempotent CSV-to-PostgreSQL loader for the Olist dataset.

Uses a single-transaction truncate-and-reload strategy with psycopg v3 COPY:
- Running ingestion multiple times yields identical row counts in every table.
- A failure mid-load rolls back the entire transaction cleanly.
- Geolocation (~1M rows) is streamed row by row to avoid excessive memory usage.
"""

import csv
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from src.common.config import REPO_ROOT, Settings, get_settings
from src.common.db import apply_schema, get_connection
from src.common.logging import get_logger
from src.ingestion.validate import (
    RejectRecord,
    WarningRecord,
    validate_category_translations,
    validate_customers,
    validate_geolocation_row,
    validate_order_items,
    validate_order_payments,
    validate_order_reviews,
    validate_orders,
    validate_products,
    validate_sellers,
    write_rejects,
    write_warnings,
)

logger = get_logger(__name__)

SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"

TABLE_FILES: dict[str, str] = {
    "product_category_translation": "product_category_name_translation.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
}

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "product_category_translation": ("product_category_name", "product_category_name_english"),
    "customers": (
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ),
    "sellers": (
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ),
    "products": (
        "product_id",
        "product_category_name",
        "product_name_length",
        "product_description_length",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ),
    "orders": (
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ),
    "order_items": (
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ),
    "order_payments": (
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ),
    "order_reviews": (
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    ),
    "geolocation": (
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ),
}

TRUNCATE_ORDER: tuple[str, ...] = (
    "order_reviews",
    "order_payments",
    "order_items",
    "orders",
    "products",
    "sellers",
    "customers",
    "product_category_translation",
    "geolocation",
)


@dataclass(frozen=True)
class TableLoadSummary:
    """Counts produced while loading a single table."""

    loaded: int
    rejected: int
    warnings: int


def _iter_csv_rows(csv_path: Path) -> Iterator[dict[str, str]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        yield from reader


def _copy_rows(
    conn: psycopg.Connection,
    table: str,
    columns: tuple[str, ...],
    rows: Iterable[tuple[Any, ...]],
) -> int:
    query = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(col) for col in columns),
    )
    count = 0
    with conn.cursor() as cur, cur.copy(query) as copy:
        for row in rows:
            copy.write_row(row)
            count += 1
    return count


def _truncate_tables(conn: psycopg.Connection) -> None:
    targets = sql.SQL(", ").join(sql.Identifier(name) for name in TRUNCATE_ORDER)
    with conn.cursor() as cur:
        cur.execute(sql.SQL("TRUNCATE TABLE {} RESTART IDENTITY CASCADE").format(targets))


def _stream_geolocation(
    csv_path: Path,
    rejects: list[RejectRecord],
) -> Iterator[tuple[Any, ...]]:
    for idx, row in enumerate(_iter_csv_rows(csv_path), start=1):
        valid_row, reject = validate_geolocation_row(row, idx)
        if reject is not None:
            rejects.append(reject)
        elif valid_row is not None:
            yield valid_row


def load_all(
    settings: Settings | None = None,
    schema_path: Path = SCHEMA_PATH,
) -> dict[str, TableLoadSummary]:
    """Validate and idempotently load all 9 Olist CSV files into PostgreSQL."""
    cfg = settings or get_settings()
    raw_dir = cfg.data_raw_dir

    for table, filename in TABLE_FILES.items():
        path = raw_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Missing CSV for table '{table}': {path}")

    all_rejects: list[RejectRecord] = []
    all_warnings: list[WarningRecord] = []
    summaries: dict[str, TableLoadSummary] = {}

    logger.info("Validating dimension and fact tables from %s", raw_dir)

    categories = validate_category_translations(
        _iter_csv_rows(raw_dir / TABLE_FILES["product_category_translation"])
    )
    customers = validate_customers(_iter_csv_rows(raw_dir / TABLE_FILES["customers"]))
    sellers = validate_sellers(_iter_csv_rows(raw_dir / TABLE_FILES["sellers"]))
    products = validate_products(_iter_csv_rows(raw_dir / TABLE_FILES["products"]))

    valid_customer_ids = {row[0] for row in customers.valid_rows}
    valid_seller_ids = {row[0] for row in sellers.valid_rows}
    valid_product_ids = {row[0] for row in products.valid_rows}

    orders = validate_orders(
        _iter_csv_rows(raw_dir / TABLE_FILES["orders"]),
        valid_customer_ids=valid_customer_ids,
    )
    valid_order_ids = {row[0] for row in orders.valid_rows}

    order_items = validate_order_items(
        _iter_csv_rows(raw_dir / TABLE_FILES["order_items"]),
        valid_order_ids=valid_order_ids,
        valid_product_ids=valid_product_ids,
        valid_seller_ids=valid_seller_ids,
    )
    order_payments = validate_order_payments(
        _iter_csv_rows(raw_dir / TABLE_FILES["order_payments"]),
        valid_order_ids=valid_order_ids,
    )
    order_reviews = validate_order_reviews(
        _iter_csv_rows(raw_dir / TABLE_FILES["order_reviews"]),
        valid_order_ids=valid_order_ids,
    )

    validated = {
        "product_category_translation": categories,
        "customers": customers,
        "sellers": sellers,
        "products": products,
        "orders": orders,
        "order_items": order_items,
        "order_payments": order_payments,
        "order_reviews": order_reviews,
    }

    for result in validated.values():
        all_rejects.extend(result.rejects)
        all_warnings.extend(result.warnings)

    logger.info("Connecting to PostgreSQL at %s:%s/%s", cfg.db_host, cfg.db_port, cfg.db_name)
    with get_connection(cfg) as conn:
        apply_schema(conn, schema_path)
        _truncate_tables(conn)

        for table, result in validated.items():
            loaded = _copy_rows(conn, table, TABLE_COLUMNS[table], result.valid_rows)
            summaries[table] = TableLoadSummary(
                loaded=loaded,
                rejected=len(result.rejects),
                warnings=len(result.warnings),
            )
            logger.info(
                "Loaded table=%s rows=%d rejected=%d warnings=%d",
                table,
                loaded,
                len(result.rejects),
                len(result.warnings),
            )

        geo_rejects: list[RejectRecord] = []
        geo_loaded = _copy_rows(
            conn,
            "geolocation",
            TABLE_COLUMNS["geolocation"],
            _stream_geolocation(raw_dir / TABLE_FILES["geolocation"], geo_rejects),
        )
        all_rejects.extend(geo_rejects)
        summaries["geolocation"] = TableLoadSummary(
            loaded=geo_loaded,
            rejected=len(geo_rejects),
            warnings=0,
        )
        logger.info(
            "Loaded table=geolocation rows=%d rejected=%d warnings=0",
            geo_loaded,
            len(geo_rejects),
        )

    rejects_path = cfg.data_processed_dir / "rejects.csv"
    warnings_path = cfg.data_processed_dir / "data_quality_warnings.csv"
    write_rejects(all_rejects, rejects_path)
    write_warnings(all_warnings, warnings_path)
    logger.info(
        "Ingestion complete. total_rejects=%d (%s) total_warnings=%d (%s)",
        len(all_rejects),
        rejects_path,
        len(all_warnings),
        warnings_path,
    )
    return summaries


def main() -> None:
    """CLI entrypoint for `python -m src.ingestion.load`."""
    summaries = load_all()
    for table, summary in summaries.items():
        print(
            f"{table}: loaded={summary.loaded} "
            f"rejected={summary.rejected} warnings={summary.warnings}"
        )


if __name__ == "__main__":
    main()
