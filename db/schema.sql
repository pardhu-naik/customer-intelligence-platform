-- Customer Intelligence Platform: PostgreSQL 16 normalized schema for Olist data.
-- Design notes (see docs/decisions.md):
--   * Zip code prefixes are stored as TEXT to preserve leading zeros (e.g. '01037').
--   * Timestamps are stored without time zone, matching the source CSV format.
--   * order_reviews uses composite PK (review_id, order_id) because 789 review_ids
--     appear on multiple orders in the raw dataset.
--   * products omits a hard FK to product_category_translation because two source
--     categories ('pc_gamer', 'portateis_cozinha_e_preparadores_de_alimentos') are
--     absent from the translation CSV; queries use LEFT JOIN instead.
--   * Source typo columns product_name_lenght / product_description_lenght are
--     normalized to product_name_length / product_description_length.
--   * geolocation uses a surrogate identity PK because zip prefixes repeat many times.

CREATE TABLE IF NOT EXISTS product_category_translation (
    product_category_name TEXT PRIMARY KEY,
    product_category_name_english TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    customer_unique_id TEXT NOT NULL,
    customer_zip_code_prefix TEXT NOT NULL,
    customer_city TEXT NOT NULL,
    customer_state CHAR(2) NOT NULL CHECK (char_length(customer_state) = 2)
);

CREATE TABLE IF NOT EXISTS sellers (
    seller_id TEXT PRIMARY KEY,
    seller_zip_code_prefix TEXT NOT NULL,
    seller_city TEXT NOT NULL,
    seller_state CHAR(2) NOT NULL CHECK (char_length(seller_state) = 2)
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    product_category_name TEXT NULL,
    product_name_length INTEGER NULL CHECK (product_name_length >= 0),
    product_description_length INTEGER NULL CHECK (product_description_length >= 0),
    product_photos_qty INTEGER NULL CHECK (product_photos_qty >= 0),
    product_weight_g INTEGER NULL CHECK (product_weight_g >= 0),
    product_length_cm INTEGER NULL CHECK (product_length_cm >= 0),
    product_height_cm INTEGER NULL CHECK (product_height_cm >= 0),
    product_width_cm INTEGER NULL CHECK (product_width_cm >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    order_status TEXT NOT NULL,
    order_purchase_timestamp TIMESTAMP NOT NULL,
    order_approved_at TIMESTAMP NULL,
    order_delivered_carrier_date TIMESTAMP NULL,
    order_delivered_customer_date TIMESTAMP NULL,
    order_estimated_delivery_date TIMESTAMP NOT NULL,
    CONSTRAINT chk_orders_delivered_after_purchase CHECK (
        order_delivered_customer_date IS NULL
        OR order_delivered_customer_date >= order_purchase_timestamp
    )
);

CREATE TABLE IF NOT EXISTS order_items (
    order_id TEXT NOT NULL REFERENCES orders (order_id),
    order_item_id INTEGER NOT NULL CHECK (order_item_id >= 1),
    product_id TEXT NOT NULL REFERENCES products (product_id),
    seller_id TEXT NOT NULL REFERENCES sellers (seller_id),
    shipping_limit_date TIMESTAMP NOT NULL,
    price NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    freight_value NUMERIC(12, 2) NOT NULL CHECK (freight_value >= 0),
    PRIMARY KEY (order_id, order_item_id)
);

CREATE TABLE IF NOT EXISTS order_payments (
    order_id TEXT NOT NULL REFERENCES orders (order_id),
    payment_sequential INTEGER NOT NULL CHECK (payment_sequential >= 1),
    payment_type TEXT NOT NULL,
    payment_installments INTEGER NOT NULL CHECK (payment_installments >= 0),
    payment_value NUMERIC(12, 2) NOT NULL CHECK (payment_value >= 0),
    PRIMARY KEY (order_id, payment_sequential)
);

CREATE TABLE IF NOT EXISTS order_reviews (
    review_id TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES orders (order_id),
    review_score SMALLINT NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    review_comment_title TEXT NULL,
    review_comment_message TEXT NULL,
    review_creation_date TIMESTAMP NOT NULL,
    review_answer_timestamp TIMESTAMP NOT NULL,
    PRIMARY KEY (review_id, order_id)
);

CREATE TABLE IF NOT EXISTS geolocation (
    geolocation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    geolocation_zip_code_prefix TEXT NOT NULL,
    geolocation_lat DOUBLE PRECISION NOT NULL CHECK (geolocation_lat BETWEEN -90 AND 90),
    geolocation_lng DOUBLE PRECISION NOT NULL CHECK (geolocation_lng BETWEEN -180 AND 180),
    geolocation_city TEXT NOT NULL,
    geolocation_state CHAR(2) NOT NULL CHECK (char_length(geolocation_state) = 2)
);

-- Indexes on frequent join keys, groupings, and time-range filters
CREATE INDEX IF NOT EXISTS idx_customers_unique_id ON customers (customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_customers_state ON customers (customer_state);
CREATE INDEX IF NOT EXISTS idx_customers_zip_prefix ON customers (customer_zip_code_prefix);

CREATE INDEX IF NOT EXISTS idx_sellers_state ON sellers (seller_state);
CREATE INDEX IF NOT EXISTS idx_sellers_zip_prefix ON sellers (seller_zip_code_prefix);

CREATE INDEX IF NOT EXISTS idx_products_category ON products (product_category_name);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_purchase_ts ON orders (order_purchase_timestamp);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (order_status);
CREATE INDEX IF NOT EXISTS idx_orders_delivered_customer_ts
    ON orders (order_delivered_customer_date);

CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items (product_id);
CREATE INDEX IF NOT EXISTS idx_order_items_seller_id ON order_items (seller_id);

CREATE INDEX IF NOT EXISTS idx_order_payments_type ON order_payments (payment_type);

CREATE INDEX IF NOT EXISTS idx_order_reviews_order_id ON order_reviews (order_id);
CREATE INDEX IF NOT EXISTS idx_order_reviews_score ON order_reviews (review_score);

CREATE INDEX IF NOT EXISTS idx_geolocation_zip_prefix
    ON geolocation (geolocation_zip_code_prefix);
