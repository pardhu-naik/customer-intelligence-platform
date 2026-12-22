"""Seed a small synthetic PostgreSQL dataset so all SQL tests run in CI.

Raw Olist CSVs are gitignored and never checked into CI. This script applies
db/schema.sql and inserts 35 delivered orders (plus repeat buyers, reviews,
categories, payments, and geolocation) so every query in sql/analysis/ returns
non-empty rows, including Q4's HAVING COUNT(*) >= 30 seller volume guard.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from src.common.config import REPO_ROOT, get_settings
from src.common.db import apply_schema, get_connection

SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


def seed_database() -> None:
    """Apply schema, truncate tables, and insert synthetic fixture records."""
    cfg = get_settings()
    base_ts = datetime(2018, 1, 10, 12, 0, 0)

    with get_connection(cfg) as conn:
        apply_schema(conn, SCHEMA_PATH)
        with conn.cursor() as cur:
            cur.execute(
                """
                TRUNCATE TABLE
                    order_reviews,
                    order_payments,
                    order_items,
                    orders,
                    products,
                    sellers,
                    customers,
                    product_category_translation,
                    geolocation
                RESTART IDENTITY CASCADE;
                """
            )

            cur.execute(
                """
                INSERT INTO product_category_translation
                    (product_category_name, product_category_name_english)
                VALUES
                    ('beleza_saude', 'health_beauty'),
                    ('brinquedos', 'toys');
                """
            )

            cur.execute(
                """
                INSERT INTO sellers
                    (seller_id, seller_zip_code_prefix, seller_city, seller_state)
                VALUES
                    ('s1', '01037', 'sao paulo', 'SP'),
                    ('s2', '20040', 'rio de janeiro', 'RJ');
                """
            )

            cur.execute(
                """
                INSERT INTO products (
                    product_id,
                    product_category_name,
                    product_name_length,
                    product_description_length,
                    product_photos_qty,
                    product_weight_g,
                    product_length_cm,
                    product_height_cm,
                    product_width_cm
                )
                VALUES
                    ('p1', 'beleza_saude', 40, 200, 2, 500, 20, 10, 15),
                    ('p2', 'brinquedos', 30, 150, 1, 800, 25, 15, 20),
                    ('p3', NULL, 20, 100, 1, 300, 15, 10, 10);
                """
            )

            cur.execute(
                """
                INSERT INTO geolocation (
                    geolocation_zip_code_prefix,
                    geolocation_lat,
                    geolocation_lng,
                    geolocation_city,
                    geolocation_state
                )
                VALUES
                    ('01037', -23.5505, -46.6333, 'sao paulo', 'SP'),
                    ('20040', -22.9068, -43.1729, 'rio de janeiro', 'RJ');
                """
            )

            for i in range(1, 36):
                order_id = f"o{i:03d}"
                customer_id = f"c{i:03d}"
                # Reuse first 3 unique IDs so repeat-purchase and cohort queries match.
                unique_id = f"u{(i % 3) + 1:02d}" if i <= 6 else f"u{i:02d}"

                is_rj = i % 2 == 0
                zip_prefix = "20040" if is_rj else "01037"
                city = "rio de janeiro" if is_rj else "sao paulo"
                state = "RJ" if is_rj else "SP"

                month_offset = (i - 1) % 3
                purchase_ts = base_ts + timedelta(days=month_offset * 30 + (i % 10))
                est_ts = purchase_ts + timedelta(days=10)
                is_late = i % 3 == 0
                deliv_ts = est_ts + timedelta(days=4 if is_late else -2)

                product_id = "p1" if i % 3 == 1 else ("p2" if i % 3 == 2 else "p3")
                price = Decimal("100.00") + Decimal(i)
                freight = Decimal("15.00")
                pay_type = "credit_card" if i % 2 == 1 else "boleto"
                installments = 3 if pay_type == "credit_card" else 1
                score = 1 if is_late else 5

                cur.execute(
                    """
                    INSERT INTO customers (
                        customer_id,
                        customer_unique_id,
                        customer_zip_code_prefix,
                        customer_city,
                        customer_state
                    )
                    VALUES (%s, %s, %s, %s, %s);
                    """,
                    (customer_id, unique_id, zip_prefix, city, state),
                )
                cur.execute(
                    """
                    INSERT INTO orders (
                        order_id,
                        customer_id,
                        order_status,
                        order_purchase_timestamp,
                        order_approved_at,
                        order_delivered_carrier_date,
                        order_delivered_customer_date,
                        order_estimated_delivery_date
                    )
                    VALUES (%s, %s, 'delivered', %s, %s, %s, %s, %s);
                    """,
                    (
                        order_id,
                        customer_id,
                        purchase_ts,
                        purchase_ts + timedelta(hours=1),
                        purchase_ts + timedelta(days=1),
                        deliv_ts,
                        est_ts,
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO order_items (
                        order_id,
                        order_item_id,
                        product_id,
                        seller_id,
                        shipping_limit_date,
                        price,
                        freight_value
                    )
                    VALUES (%s, 1, %s, 's1', %s, %s, %s);
                    """,
                    (order_id, product_id, purchase_ts + timedelta(days=2), price, freight),
                )
                cur.execute(
                    """
                    INSERT INTO order_payments (
                        order_id,
                        payment_sequential,
                        payment_type,
                        payment_installments,
                        payment_value
                    )
                    VALUES (%s, 1, %s, %s, %s);
                    """,
                    (order_id, pay_type, installments, price + freight),
                )
                cur.execute(
                    """
                    INSERT INTO order_reviews (
                        review_id,
                        order_id,
                        review_score,
                        review_comment_title,
                        review_comment_message,
                        review_creation_date,
                        review_answer_timestamp
                    )
                    VALUES (%s, %s, %s, NULL, NULL, %s, %s);
                    """,
                    (
                        f"r{i:03d}",
                        order_id,
                        score,
                        deliv_ts + timedelta(days=1),
                        deliv_ts + timedelta(days=2),
                    ),
                )


if __name__ == "__main__":
    seed_database()
