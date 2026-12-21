"""Unit tests for Phase 1 ingestion validation, config, and schema alignment."""

import csv
import json
from decimal import Decimal
from pathlib import Path

from src.common.config import REPO_ROOT, get_settings
from src.ingestion.load import TABLE_COLUMNS, TABLE_FILES, TRUNCATE_ORDER
from src.ingestion.validate import (
    validate_category_translations,
    validate_customers,
    validate_geolocation,
    validate_order_items,
    validate_order_payments,
    validate_order_reviews,
    validate_orders,
    validate_products,
    validate_sellers,
    write_rejects,
    write_warnings,
)


def test_category_translations_null_and_duplicate_pk() -> None:
    rows = [
        {"product_category_name": "beleza_saude", "product_category_name_english": "health_beauty"},
        {"product_category_name": "beleza_saude", "product_category_name_english": "dup"},
        {"product_category_name": "", "product_category_name_english": "missing_key"},
    ]
    res = validate_category_translations(rows)
    assert len(res.valid_rows) == 1
    assert [r.reason for r in res.rejects] == [
        "duplicate_pk:product_category_name",
        "null_or_empty:product_category_name",
    ]


def test_customers_preserves_leading_zero_zip_and_checks_state() -> None:
    rows = [
        {
            "customer_id": "c1",
            "customer_unique_id": "u1",
            "customer_zip_code_prefix": "01037",
            "customer_city": "sao paulo",
            "customer_state": "sp",
        },
        {
            "customer_id": "c1",
            "customer_unique_id": "u2",
            "customer_zip_code_prefix": "01037",
            "customer_city": "sao paulo",
            "customer_state": "SP",
        },
        {
            "customer_id": "c2",
            "customer_unique_id": "u2",
            "customer_zip_code_prefix": "01037",
            "customer_city": "sao paulo",
            "customer_state": "SAO",
        },
        {
            "customer_id": "",
            "customer_unique_id": "u3",
            "customer_zip_code_prefix": "01037",
            "customer_city": "sao paulo",
            "customer_state": "SP",
        },
    ]
    res = validate_customers(rows)
    assert res.valid_rows == [("c1", "u1", "01037", "sao paulo", "SP")]
    assert [r.reason for r in res.rejects] == [
        "duplicate_pk:customer_id",
        "invalid_state:customer_state",
        "null_or_empty:customer_id",
    ]


def test_sellers_validation() -> None:
    rows = [
        {
            "seller_id": "s1",
            "seller_zip_code_prefix": "03001",
            "seller_city": "sao paulo",
            "seller_state": "SP",
        },
        {
            "seller_id": "s1",
            "seller_zip_code_prefix": "03001",
            "seller_city": "sao paulo",
            "seller_state": "SP",
        },
        {
            "seller_id": "s2",
            "seller_zip_code_prefix": "",
            "seller_city": "rio",
            "seller_state": "RJ",
        },
    ]
    res = validate_sellers(rows)
    assert len(res.valid_rows) == 1
    assert res.valid_rows[0][1] == "03001"
    assert [r.reason for r in res.rejects] == [
        "duplicate_pk:seller_id",
        "null_or_empty:seller_zip_code_prefix",
    ]


def test_products_normalizes_typo_columns_and_allows_missing_category() -> None:
    rows = [
        {
            "product_id": "p1",
            "product_category_name": "",
            "product_name_lenght": "40",
            "product_description_lenght": "287",
            "product_photos_qty": "1",
            "product_weight_g": "225",
            "product_length_cm": "16",
            "product_height_cm": "10",
            "product_width_cm": "14",
        },
        {
            "product_id": "p2",
            "product_category_name": "pc_gamer",
            "product_name_lenght": "30.0",
            "product_description_lenght": "",
            "product_photos_qty": "",
            "product_weight_g": "-5",
            "product_length_cm": "10",
            "product_height_cm": "10",
            "product_width_cm": "10",
        },
        {
            "product_id": "p1",
            "product_category_name": "beleza_saude",
            "product_name_lenght": "10",
            "product_description_lenght": "20",
            "product_photos_qty": "1",
            "product_weight_g": "100",
            "product_length_cm": "10",
            "product_height_cm": "10",
            "product_width_cm": "10",
        },
    ]
    res = validate_products(rows)
    assert res.valid_rows == [("p1", None, 40, 287, 1, 225, 16, 10, 14)]
    assert [r.reason for r in res.rejects] == [
        "negative_or_below_min:product_weight_g",
        "duplicate_pk:product_id",
    ]


def test_orders_option_a_date_rules_fk_and_duplicate_pk() -> None:
    rows = [
        # Valid delivered order
        {
            "order_id": "o1",
            "customer_id": "c1",
            "order_status": "delivered",
            "order_purchase_timestamp": "2018-01-01 10:00:00",
            "order_approved_at": "2018-01-01 11:00:00",
            "order_delivered_carrier_date": "2018-01-02 10:00:00",
            "order_delivered_customer_date": "2018-01-05 10:00:00",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
        # Option A: carrier < purchase -> kept with warning
        {
            "order_id": "o2",
            "customer_id": "c1",
            "order_status": "delivered",
            "order_purchase_timestamp": "2018-01-02 10:00:00",
            "order_approved_at": "2018-01-02 11:00:00",
            "order_delivered_carrier_date": "2018-01-01 10:00:00",
            "order_delivered_customer_date": "2018-01-05 10:00:00",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
        # Option A: delivered < carrier (but >= purchase) -> kept with warning
        {
            "order_id": "o3",
            "customer_id": "c1",
            "order_status": "delivered",
            "order_purchase_timestamp": "2018-01-01 10:00:00",
            "order_approved_at": "",
            "order_delivered_carrier_date": "2018-01-06 10:00:00",
            "order_delivered_customer_date": "2018-01-04 10:00:00",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
        # Hard reject: delivered < purchase
        {
            "order_id": "o4",
            "customer_id": "c1",
            "order_status": "delivered",
            "order_purchase_timestamp": "2018-01-05 10:00:00",
            "order_approved_at": "",
            "order_delivered_carrier_date": "2018-01-06 10:00:00",
            "order_delivered_customer_date": "2018-01-04 10:00:00",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
        # Reject: missing FK customer_id
        {
            "order_id": "o5",
            "customer_id": "missing",
            "order_status": "shipped",
            "order_purchase_timestamp": "2018-01-01 10:00:00",
            "order_approved_at": "",
            "order_delivered_carrier_date": "",
            "order_delivered_customer_date": "",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
        # Reject: duplicate PK
        {
            "order_id": "o1",
            "customer_id": "c1",
            "order_status": "delivered",
            "order_purchase_timestamp": "2018-01-01 10:00:00",
            "order_approved_at": "",
            "order_delivered_carrier_date": "",
            "order_delivered_customer_date": "",
            "order_estimated_delivery_date": "2018-01-10 00:00:00",
        },
    ]
    res = validate_orders(rows, valid_customer_ids={"c1"})
    assert [row[0] for row in res.valid_rows] == ["o1", "o2", "o3"]
    assert [w.reason for w in res.warnings] == [
        "anomaly_date:carrier_before_purchase",
        "anomaly_date:delivered_before_carrier",
    ]
    assert [r.reason for r in res.rejects] == [
        "impossible_date:delivered_before_purchase",
        "fk_missing:customer_id",
        "duplicate_pk:order_id",
    ]


def test_order_items_checks_amounts_fks_and_composite_pk() -> None:
    base = {
        "order_id": "o1",
        "order_item_id": "1",
        "product_id": "p1",
        "seller_id": "s1",
        "shipping_limit_date": "2018-01-03 10:00:00",
        "price": "50.00",
        "freight_value": "12.50",
    }
    rows = [
        base,
        {**base},
        {**base, "order_item_id": "2", "price": "-1.00"},
        {**base, "order_item_id": "3", "freight_value": "-0.01"},
        {**base, "order_item_id": "4", "order_id": "o_missing"},
        {**base, "order_item_id": "5", "product_id": "p_missing"},
        {**base, "order_item_id": "6", "seller_id": "s_missing"},
    ]
    res = validate_order_items(rows, {"o1"}, {"p1"}, {"s1"})
    assert len(res.valid_rows) == 1
    assert res.valid_rows[0][5] == Decimal("50.00")
    assert [r.reason for r in res.rejects] == [
        "duplicate_pk:order_id_order_item_id",
        "negative_value:price",
        "negative_value:freight_value",
        "fk_missing:order_id",
        "fk_missing:product_id",
        "fk_missing:seller_id",
    ]


def test_order_payments_allows_zero_and_rejects_negative() -> None:
    rows = [
        {
            "order_id": "o1",
            "payment_sequential": "1",
            "payment_type": "voucher",
            "payment_installments": "0",
            "payment_value": "0.00",
        },
        {
            "order_id": "o1",
            "payment_sequential": "2",
            "payment_type": "credit_card",
            "payment_installments": "3",
            "payment_value": "-10.00",
        },
        {
            "order_id": "o_missing",
            "payment_sequential": "1",
            "payment_type": "boleto",
            "payment_installments": "1",
            "payment_value": "25.00",
        },
        {
            "order_id": "o1",
            "payment_sequential": "1",
            "payment_type": "voucher",
            "payment_installments": "1",
            "payment_value": "5.00",
        },
    ]
    res = validate_order_payments(rows, {"o1"})
    assert len(res.valid_rows) == 1
    assert res.valid_rows[0][4] == Decimal("0.00")
    assert [r.reason for r in res.rejects] == [
        "negative_value:payment_value",
        "fk_missing:order_id",
        "duplicate_pk:order_id_payment_sequential",
    ]


def test_order_reviews_composite_pk_and_score_range() -> None:
    base = {
        "review_id": "r1",
        "order_id": "o1",
        "review_score": "5",
        "review_comment_title": "",
        "review_comment_message": "great",
        "review_creation_date": "2018-01-10 00:00:00",
        "review_answer_timestamp": "2018-01-10 12:00:00",
    }
    rows = [
        base,
        # Same review_id linked to a different order is allowed in Olist.
        {**base, "order_id": "o2"},
        # Exact duplicate (review_id, order_id) is rejected.
        {**base},
        # Invalid score values.
        {**base, "review_id": "r2", "review_score": "0"},
        {**base, "review_id": "r3", "review_score": "6"},
        # Missing FK order_id.
        {**base, "review_id": "r4", "order_id": "o_missing"},
    ]
    res = validate_order_reviews(rows, {"o1", "o2"})
    assert [(r[0], r[1]) for r in res.valid_rows] == [("r1", "o1"), ("r1", "o2")]
    assert [r.reason for r in res.rejects] == [
        "duplicate_pk:review_id_order_id",
        "out_of_range:review_score",
        "out_of_range:review_score",
        "fk_missing:order_id",
    ]


def test_geolocation_coordinate_bounds_and_state() -> None:
    rows = [
        {
            "geolocation_zip_code_prefix": "01037",
            "geolocation_lat": "-23.5456",
            "geolocation_lng": "-46.6392",
            "geolocation_city": "sao paulo",
            "geolocation_state": "SP",
        },
        {
            "geolocation_zip_code_prefix": "01037",
            "geolocation_lat": "95.0",
            "geolocation_lng": "-46.6392",
            "geolocation_city": "sao paulo",
            "geolocation_state": "SP",
        },
        {
            "geolocation_zip_code_prefix": "01037",
            "geolocation_lat": "-23.5456",
            "geolocation_lng": "-181.0",
            "geolocation_city": "sao paulo",
            "geolocation_state": "SP",
        },
    ]
    res = validate_geolocation(rows)
    assert len(res.valid_rows) == 1
    assert [r.reason for r in res.rejects] == [
        "out_of_range:geolocation_lat",
        "out_of_range:geolocation_lng",
    ]


def test_write_rejects_and_warnings_csv(tmp_path: Path) -> None:
    orders_res = validate_orders(
        [
            {
                "order_id": "o_warn",
                "customer_id": "c1",
                "order_status": "delivered",
                "order_purchase_timestamp": "2018-01-05 10:00:00",
                "order_approved_at": "",
                "order_delivered_carrier_date": "2018-01-04 10:00:00",
                "order_delivered_customer_date": "2018-01-06 10:00:00",
                "order_estimated_delivery_date": "2018-01-10 00:00:00",
            },
            {
                "order_id": "o_bad",
                "customer_id": "c1",
                "order_status": "delivered",
                "order_purchase_timestamp": "2018-01-05 10:00:00",
                "order_approved_at": "",
                "order_delivered_carrier_date": "",
                "order_delivered_customer_date": "2018-01-02 10:00:00",
                "order_estimated_delivery_date": "2018-01-10 00:00:00",
            },
        ],
        valid_customer_ids={"c1"},
    )
    rejects_path = tmp_path / "rejects.csv"
    warnings_path = tmp_path / "warnings.csv"
    write_rejects(orders_res.rejects, rejects_path)
    write_warnings(orders_res.warnings, warnings_path)

    with rejects_path.open("r", encoding="utf-8", newline="") as handle:
        reject_rows = list(csv.DictReader(handle))
    assert len(reject_rows) == 1
    assert reject_rows[0]["table"] == "orders"
    assert reject_rows[0]["reason"] == "impossible_date:delivered_before_purchase"
    assert json.loads(reject_rows[0]["raw_row"])["order_id"] == "o_bad"

    with warnings_path.open("r", encoding="utf-8", newline="") as handle:
        warning_rows = list(csv.DictReader(handle))
    assert len(warning_rows) == 1
    assert warning_rows[0]["reason"] == "anomaly_date:carrier_before_purchase"
    assert json.loads(warning_rows[0]["raw_row"])["order_id"] == "o_warn"


def test_schema_matches_loader_tables_and_columns() -> None:
    schema_sql = (REPO_ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    assert set(TABLE_FILES.keys()) == set(TABLE_COLUMNS.keys()) == set(TRUNCATE_ORDER)
    for table, columns in TABLE_COLUMNS.items():
        assert f"CREATE TABLE IF NOT EXISTS {table}" in schema_sql
        for column in columns:
            assert column in schema_sql


def test_config_loads_dotenv_without_overriding(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("DB_NAME=from_dotenv\nDB_PORT=5555\n", encoding="utf-8")
    monkeypatch.setenv("DB_NAME", "from_env")
    monkeypatch.delenv("DB_PORT", raising=False)

    cfg = get_settings(env_path=env_file)
    assert cfg.db_name == "from_env"
    assert cfg.db_port == 5555
    assert "dbname=from_env" in cfg.dsn
