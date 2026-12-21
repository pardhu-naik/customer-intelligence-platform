"""Purchase-time feature engineering and chronological splitting for late-delivery prediction.

Only features known at purchase time are included in FEATURE_COLUMNS. Delivery timestamps,
carrier handoff dates, approval timestamps, shipping limit dates, order status, and review
data are explicitly blocked to prevent target leakage.
"""

from collections.abc import Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.common.config import Settings
from src.common.db import get_connection

TARGET_COL = "is_late"
ID_COL = "order_id"
TIMESTAMP_COL = "order_purchase_timestamp"

NUMERIC_FEATURES: tuple[str, ...] = (
    "total_price",
    "total_freight",
    "freight_ratio",
    "num_items",
    "num_distinct_products",
    "num_sellers",
    "total_weight_g",
    "max_weight_g",
    "total_volume_cm3",
    "avg_photos_qty",
    "same_state",
    "seller_customer_distance_km",
    "purchase_month",
    "purchase_dayofweek",
    "purchase_hour",
    "estimated_delivery_days",
    "max_installments",
    "total_payment_value",
)

CATEGORICAL_FEATURES: tuple[str, ...] = (
    "primary_category",
    "customer_state",
    "seller_state",
    "primary_payment_type",
)

FEATURE_COLUMNS: tuple[str, ...] = NUMERIC_FEATURES + CATEGORICAL_FEATURES

LEAKAGE_COLUMNS: frozenset[str] = frozenset(
    {
        "order_delivered_customer_date",
        "order_delivered_carrier_date",
        "order_approved_at",
        "shipping_limit_date",
        "order_status",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
        "days_late",
        "actual_delivery_days",
        TARGET_COL,
    }
)

RAW_TRAINING_QUERY = """
WITH geo_zip AS (
    SELECT
        geolocation_zip_code_prefix AS zip_prefix,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY geolocation_lat) AS lat,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY geolocation_lng) AS lng
    FROM geolocation
    GROUP BY geolocation_zip_code_prefix
),
item_enriched AS (
    SELECT
        oi.order_id,
        oi.order_item_id,
        oi.product_id,
        oi.seller_id,
        oi.price,
        oi.freight_value,
        p.product_weight_g,
        (
            COALESCE(p.product_length_cm, 0)
            * COALESCE(p.product_height_cm, 0)
            * COALESCE(p.product_width_cm, 0)
        ) AS item_volume_cm3,
        p.product_photos_qty,
        COALESCE(
            pct.product_category_name_english,
            p.product_category_name,
            'uncategorized'
        ) AS category_name,
        s.seller_state,
        s.seller_zip_code_prefix,
        ROW_NUMBER() OVER (
            PARTITION BY oi.order_id
            ORDER BY oi.price DESC, oi.order_item_id ASC
        ) AS item_rank
    FROM order_items oi
    LEFT JOIN products p ON p.product_id = oi.product_id
    LEFT JOIN product_category_translation pct
        ON pct.product_category_name = p.product_category_name
    LEFT JOIN sellers s ON s.seller_id = oi.seller_id
),
order_item_agg AS (
    SELECT
        order_id,
        SUM(price)::double precision AS total_price,
        SUM(freight_value)::double precision AS total_freight,
        COUNT(*)::double precision AS num_items,
        COUNT(DISTINCT product_id)::double precision AS num_distinct_products,
        COUNT(DISTINCT seller_id)::double precision AS num_sellers,
        SUM(product_weight_g)::double precision AS total_weight_g,
        MAX(product_weight_g)::double precision AS max_weight_g,
        NULLIF(SUM(item_volume_cm3), 0)::double precision AS total_volume_cm3,
        AVG(product_photos_qty)::double precision AS avg_photos_qty,
        MAX(category_name) FILTER (WHERE item_rank = 1) AS primary_category,
        MAX(seller_state) FILTER (WHERE item_rank = 1) AS seller_state,
        MAX(seller_zip_code_prefix) FILTER (WHERE item_rank = 1) AS seller_zip_code_prefix
    FROM item_enriched
    GROUP BY order_id
),
payment_ranked AS (
    SELECT
        order_id,
        payment_type,
        payment_installments,
        payment_value,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY payment_value DESC, payment_sequential ASC
        ) AS pay_rank
    FROM order_payments
),
order_payment_agg AS (
    SELECT
        order_id,
        MAX(payment_type) FILTER (WHERE pay_rank = 1) AS primary_payment_type,
        MAX(payment_installments)::double precision AS max_installments,
        SUM(payment_value)::double precision AS total_payment_value
    FROM payment_ranked
    GROUP BY order_id
)
SELECT
    o.order_id,
    o.order_purchase_timestamp,
    o.order_estimated_delivery_date,
    (o.order_delivered_customer_date > o.order_estimated_delivery_date)::int AS is_late,
    oia.total_price,
    oia.total_freight,
    oia.num_items,
    oia.num_distinct_products,
    oia.num_sellers,
    oia.total_weight_g,
    oia.max_weight_g,
    oia.total_volume_cm3,
    oia.avg_photos_qty,
    oia.primary_category,
    c.customer_state,
    oia.seller_state,
    cg.lat AS customer_lat,
    cg.lng AS customer_lng,
    sg.lat AS seller_lat,
    sg.lng AS seller_lng,
    opa.primary_payment_type,
    opa.max_installments,
    opa.total_payment_value
FROM orders o
INNER JOIN customers c ON c.customer_id = o.customer_id
LEFT JOIN order_item_agg oia ON oia.order_id = o.order_id
LEFT JOIN order_payment_agg opa ON opa.order_id = o.order_id
LEFT JOIN geo_zip cg ON cg.zip_prefix = c.customer_zip_code_prefix
LEFT JOIN geo_zip sg ON sg.zip_prefix = oia.seller_zip_code_prefix
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
ORDER BY o.order_purchase_timestamp ASC, o.order_id ASC;
"""


def haversine_km(
    lat1: np.ndarray,
    lng1: np.ndarray,
    lat2: np.ndarray,
    lng2: np.ndarray,
) -> np.ndarray:
    """Compute great-circle distance in kilometers between coordinate arrays."""
    earth_radius_km = 6371.0
    lat1_r = np.radians(lat1.astype(float))
    lng1_r = np.radians(lng1.astype(float))
    lat2_r = np.radians(lat2.astype(float))
    lng2_r = np.radians(lng2.astype(float))

    dlat = lat2_r - lat1_r
    dlng = lng2_r - lng1_r
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1_r) * np.cos(lat2_r) * np.sin(dlng / 2.0) ** 2
    a = np.clip(a, 0.0, 1.0)
    return earth_radius_km * 2.0 * np.arcsin(np.sqrt(a))


def load_raw_dataset(settings: Settings | None = None) -> pd.DataFrame:
    """Extract delivered order rows and purchase-time attributes from PostgreSQL."""
    with get_connection(settings) as conn, conn.cursor() as cur:
        cur.execute(RAW_TRAINING_QUERY)
        columns = [desc.name for desc in cur.description]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)


def assert_no_leakage(feature_columns: Sequence[str]) -> None:
    """Raise ValueError if any forbidden post-purchase column appears in feature_columns."""
    leaked = sorted(set(feature_columns) & LEAKAGE_COLUMNS)
    if leaked:
        raise ValueError(f"Leakage columns detected in feature list: {leaked}")


def build_features(
    raw_df: pd.DataFrame,
    feature_columns: Sequence[str] = FEATURE_COLUMNS,
) -> pd.DataFrame:
    """Build deterministic purchase-time feature matrix matching feature_columns."""
    assert_no_leakage(feature_columns)
    df = raw_df.copy()

    purchase_ts = pd.to_datetime(df[TIMESTAMP_COL])
    estimated_ts = pd.to_datetime(df["order_estimated_delivery_date"])

    total_price = pd.to_numeric(df["total_price"], errors="coerce")
    total_freight = pd.to_numeric(df["total_freight"], errors="coerce")
    df["total_price"] = total_price
    df["total_freight"] = total_freight
    df["freight_ratio"] = np.where(
        total_price.notna() & (total_price > 0),
        total_freight / total_price,
        np.nan,
    )

    df["same_state"] = (
        df["customer_state"].fillna("").astype(str).str.upper()
        == df["seller_state"].fillna("").astype(str).str.upper()
    ).astype(float)

    df["seller_customer_distance_km"] = haversine_km(
        pd.to_numeric(df["seller_lat"], errors="coerce").to_numpy(),
        pd.to_numeric(df["seller_lng"], errors="coerce").to_numpy(),
        pd.to_numeric(df["customer_lat"], errors="coerce").to_numpy(),
        pd.to_numeric(df["customer_lng"], errors="coerce").to_numpy(),
    )

    df["purchase_month"] = purchase_ts.dt.month.astype(float)
    df["purchase_dayofweek"] = purchase_ts.dt.day_of_week.astype(float)
    df["purchase_hour"] = purchase_ts.dt.hour.astype(float)
    df["estimated_delivery_days"] = (estimated_ts - purchase_ts).dt.total_seconds() / 86400.0

    for col in NUMERIC_FEATURES:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)

    for col in CATEGORICAL_FEATURES:
        if col in df.columns:
            df[col] = df[col].fillna("unknown").astype(str)

    return df.loc[:, list(feature_columns)].copy()


def chronological_split(
    raw_df: pd.DataFrame,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split orders chronologically by purchase timestamp into train, validation, and test."""
    if not (0.0 < train_frac < 1.0 and 0.0 < val_frac < 1.0 and train_frac + val_frac < 1.0):
        raise ValueError("train_frac and val_frac must be in (0, 1) and sum to less than 1.")

    ordered = raw_df.sort_values([TIMESTAMP_COL, ID_COL], kind="mergesort").reset_index(drop=True)
    n_total = len(ordered)
    train_end = int(n_total * train_frac)
    val_end = int(n_total * (train_frac + val_frac))

    train_df = ordered.iloc[:train_end].copy()
    val_df = ordered.iloc[train_end:val_end].copy()
    test_df = ordered.iloc[val_end:].copy()
    return train_df, val_df, test_df


def split_feature_types(feature_columns: Sequence[str]) -> tuple[list[str], list[str]]:
    """Partition feature_columns into numeric and categorical lists preserving order."""
    numeric = [col for col in feature_columns if col in NUMERIC_FEATURES]
    categorical = [col for col in feature_columns if col in CATEGORICAL_FEATURES]
    return numeric, categorical


def build_preprocessor(
    feature_columns: Sequence[str] = FEATURE_COLUMNS,
    *,
    scale_numeric: bool = False,
) -> ColumnTransformer:
    """Create a scikit-learn preprocessor fit strictly on the training split."""
    assert_no_leakage(feature_columns)
    numeric_cols, categorical_cols = split_feature_types(feature_columns)

    num_steps: list[tuple[str, object]] = [("imputer", SimpleImputer(strategy="median"))]
    if scale_numeric:
        num_steps.append(("scaler", StandardScaler()))

    cat_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
            ("encoder", OneHotEncoder(handle_unknown="ignore")),
        ]
    )

    transformers: list[tuple[str, object, list[str]]] = []
    if numeric_cols:
        transformers.append(("num", Pipeline(steps=num_steps), numeric_cols))
    if categorical_cols:
        transformers.append(("cat", cat_pipeline, categorical_cols))

    return ColumnTransformer(transformers=transformers, remainder="drop")
