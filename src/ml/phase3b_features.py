"""Strictly leakage-free Phase 3b feature engineering (causal history + holiday/week).

Guarantees:
1. Every historical feature for order i purchased at t_i uses ONLY orders j whose
   order_delivered_customer_date < t_i (strictly delivered before purchase).
2. In mode="train_only", the historical pool is additionally restricted to training
   orders only, so zero validation or test outcomes ever influence any feature.
3. In mode="causal_expanding", the pool may include prior orders from any split as
   long as they were strictly delivered before t_i (simulating live online serving).
"""

import bisect
import math
from collections import defaultdict, deque
from collections.abc import Sequence
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

from src.common.config import Settings
from src.common.db import get_connection
from src.ml.features import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    ID_COL,
    NUMERIC_FEATURES,
    TARGET_COL,
    TIMESTAMP_COL,
    assert_no_leakage,
    build_features,
)

HistoryMode = Literal["train_only", "causal_expanding"]

DELIVERED_COL = "order_delivered_customer_date"
SELLER_ID_COL = "primary_seller_id"

# Verified Brazilian major public & e-commerce dates covering 2016-2018.
BLACK_FRIDAY_DATES: tuple[date, ...] = (
    date(2016, 11, 25),
    date(2017, 11, 24),
    date(2018, 11, 23),
)

MAJOR_HOLIDAY_DATES: tuple[date, ...] = (
    # Fixed national / e-commerce dates
    date(2016, 9, 7),
    date(2016, 10, 12),
    date(2016, 11, 2),
    date(2016, 11, 15),
    date(2016, 11, 25),  # Black Friday
    date(2016, 12, 25),  # Christmas
    date(2017, 1, 1),  # New Year
    date(2017, 2, 28),  # Carnival Tuesday
    date(2017, 4, 14),  # Good Friday
    date(2017, 4, 21),  # Tiradentes
    date(2017, 5, 1),  # Labor Day
    date(2017, 5, 14),  # Mother's Day (2nd Sun May)
    date(2017, 6, 12),  # Dia dos Namorados
    date(2017, 8, 13),  # Father's Day (2nd Sun Aug)
    date(2017, 9, 7),  # Independence Day
    date(2017, 10, 12),  # Nossa Senhora Aparecida
    date(2017, 11, 2),  # Finados
    date(2017, 11, 15),  # Republic Day
    date(2017, 11, 24),  # Black Friday
    date(2017, 12, 25),  # Christmas
    date(2018, 1, 1),  # New Year
    date(2018, 2, 13),  # Carnival Tuesday
    date(2018, 3, 30),  # Good Friday
    date(2018, 4, 21),  # Tiradentes
    date(2018, 5, 1),  # Labor Day
    date(2018, 5, 13),  # Mother's Day (2nd Sun May)
    date(2018, 6, 12),  # Dia dos Namorados
    date(2018, 8, 12),  # Father's Day (2nd Sun Aug)
    date(2018, 9, 7),  # Independence Day
    date(2018, 10, 12),  # Nossa Senhora Aparecida
    date(2018, 11, 2),  # Finados
    date(2018, 11, 15),  # Republic Day
    date(2018, 11, 23),  # Black Friday
    date(2018, 12, 25),  # Christmas
)

PHASE3B_EXTRA_NUMERIC: tuple[str, ...] = (
    "seller_hist_late_rate",
    "seller_hist_delivered_count",
    "route_hist_late_rate",
    "route_hist_delivered_count",
    "seller_recent_delivered_30d",
    "seller_hist_median_delivery_days",
    "est_slack_vs_seller_typical",
    "purchase_week",
    "purchase_week_sin",
    "purchase_week_cos",
    "days_to_nearest_holiday",
    "days_to_black_friday",
    "is_holiday_window_7d",
)

PHASE3B_NUMERIC_FEATURES: tuple[str, ...] = NUMERIC_FEATURES + PHASE3B_EXTRA_NUMERIC
PHASE3B_FEATURE_COLUMNS: tuple[str, ...] = PHASE3B_NUMERIC_FEATURES + CATEGORICAL_FEATURES

RAW_PHASE3B_QUERY = """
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
        MAX(seller_id) FILTER (WHERE item_rank = 1) AS primary_seller_id,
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
    o.order_delivered_customer_date,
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
    oia.primary_seller_id,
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


def load_phase3b_raw_dataset(settings: Settings | None = None) -> pd.DataFrame:
    """Load delivered orders plus seller ID and delivery timestamp for causal feature building."""
    with get_connection(settings) as conn, conn.cursor() as cur:
        cur.execute(RAW_PHASE3B_QUERY)
        columns = [desc.name for desc in cur.description]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)


def _median_from_sorted(values: list[float]) -> float:
    n = len(values)
    if n == 0:
        return math.nan
    mid = n // 2
    if n % 2 == 1:
        return values[mid]
    return 0.5 * (values[mid - 1] + values[mid])


def add_calendar_and_holiday_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute purchase-week cyclical encodings and Brazilian holiday proximity features."""
    purchase_ts = pd.to_datetime(df[TIMESTAMP_COL])
    purchase_ordinals = purchase_ts.dt.normalize().map(lambda ts: ts.toordinal()).to_numpy()
    holiday_ordinals = np.array([d.toordinal() for d in MAJOR_HOLIDAY_DATES], dtype=np.int64)
    bf_ordinals = np.array([d.toordinal() for d in BLACK_FRIDAY_DATES], dtype=np.int64)

    iso_week = purchase_ts.dt.isocalendar().week.astype(float).to_numpy()
    angle = 2.0 * math.pi * iso_week / 52.1775

    # Vectorized nearest unsigned distance in days.
    holiday_dists = np.min(np.abs(purchase_ordinals[:, None] - holiday_ordinals[None, :]), axis=1)
    bf_dists = np.min(np.abs(purchase_ordinals[:, None] - bf_ordinals[None, :]), axis=1)

    return pd.DataFrame(
        {
            "purchase_week": iso_week,
            "purchase_week_sin": np.sin(angle),
            "purchase_week_cos": np.cos(angle),
            "days_to_nearest_holiday": holiday_dists.astype(float),
            "days_to_black_friday": bf_dists.astype(float),
            "is_holiday_window_7d": (holiday_dists <= 7).astype(float),
        },
        index=df.index,
    )


def compute_causal_historical_features(
    raw_df: pd.DataFrame,
    *,
    mode: HistoryMode = "train_only",
    train_order_ids: set[str] | None = None,
    seller_smoothing_m: float = 10.0,
    route_smoothing_m: float = 20.0,
    recent_window_days: int = 30,
) -> pd.DataFrame:
    """Build strictly causal historical features using orders delivered BEFORE purchase date.

    Uses a two-pointer event sweep:
      - Query order i is processed at purchase_ts = i.order_purchase_timestamp.
      - Before reading stats for i, every eligible pool order j with
        j.order_delivered_customer_date < purchase_ts is incorporated into the state.
      - In mode="train_only", only orders with order_id in train_order_ids are eligible
        to enter the pool (so zero val/test labels or counts ever leak into any split).
    """
    if mode == "train_only" and train_order_ids is None:
        raise ValueError("train_order_ids is required when mode='train_only'.")

    n_rows = len(raw_df)
    purchase_ns = (
        pd.to_datetime(raw_df[TIMESTAMP_COL]).astype("datetime64[ns]").astype("int64").to_numpy()
    )
    delivered_ns = (
        pd.to_datetime(raw_df[DELIVERED_COL]).astype("datetime64[ns]").astype("int64").to_numpy()
    )
    estimated_ns = (
        pd.to_datetime(raw_df["order_estimated_delivery_date"])
        .astype("datetime64[ns]")
        .astype("int64")
        .to_numpy()
    )

    order_ids = raw_df[ID_COL].astype(str).to_numpy()
    sellers = raw_df[SELLER_ID_COL].fillna("unknown").astype(str).to_numpy()
    seller_states = raw_df["seller_state"].fillna("unknown").astype(str).str.upper().to_numpy()
    customer_states = raw_df["customer_state"].fillna("unknown").astype(str).str.upper().to_numpy()
    labels = raw_df[TARGET_COL].to_numpy(dtype=int)

    ns_per_day = 86_400 * 1_000_000_000
    window_ns = recent_window_days * ns_per_day
    est_days = (estimated_ns - purchase_ns) / ns_per_day
    actual_days = (delivered_ns - purchase_ns) / ns_per_day

    # Order indices sorted by purchase timestamp (query order) and delivery timestamp (event order).
    query_order = np.argsort(purchase_ns, kind="mergesort")
    if mode == "train_only":
        assert train_order_ids is not None
        pool_mask = np.array([oid in train_order_ids for oid in order_ids], dtype=bool)
    else:
        pool_mask = np.ones(n_rows, dtype=bool)

    pool_indices = np.flatnonzero(pool_mask)
    delivery_order = pool_indices[np.argsort(delivered_ns[pool_indices], kind="mergesort")]

    seller_late_sum: dict[str, int] = defaultdict(int)
    seller_count: dict[str, int] = defaultdict(int)
    seller_durations: dict[str, list[float]] = defaultdict(list)
    seller_recent_deliv: dict[str, deque[int]] = defaultdict(deque)

    route_late_sum: dict[str, int] = defaultdict(int)
    route_count: dict[str, int] = defaultdict(int)

    global_late_sum = 0
    global_count = 0

    out_seller_rate = np.full(n_rows, np.nan, dtype=float)
    out_seller_cnt = np.zeros(n_rows, dtype=float)
    out_route_rate = np.full(n_rows, np.nan, dtype=float)
    out_route_cnt = np.zeros(n_rows, dtype=float)
    out_recent_30d = np.zeros(n_rows, dtype=float)
    out_seller_med = np.full(n_rows, np.nan, dtype=float)
    out_est_slack = np.full(n_rows, np.nan, dtype=float)

    ev_ptr = 0
    n_events = len(delivery_order)

    for q_idx in query_order:
        t_purchase = int(purchase_ns[q_idx])

        # Incorporate ONLY orders strictly delivered BEFORE this order's purchase timestamp.
        while ev_ptr < n_events:
            e_idx = int(delivery_order[ev_ptr])
            t_deliv = int(delivered_ns[e_idx])
            if t_deliv >= t_purchase:
                break

            s_id = sellers[e_idx]
            r_key = f"{seller_states[e_idx]}->{customer_states[e_idx]}"
            y_val = int(labels[e_idx])
            dur = float(actual_days[e_idx])

            global_count += 1
            global_late_sum += y_val

            seller_count[s_id] += 1
            seller_late_sum[s_id] += y_val
            bisect.insort(seller_durations[s_id], dur)
            seller_recent_deliv[s_id].append(t_deliv)

            route_count[r_key] += 1
            route_late_sum[r_key] += y_val
            ev_ptr += 1

        s_id = sellers[q_idx]
        r_key = f"{seller_states[q_idx]}->{customer_states[q_idx]}"

        # Expire deliveries older than [t_purchase - recent_window_days, t_purchase).
        cutoff = t_purchase - window_ns
        dq = seller_recent_deliv.get(s_id)
        if dq:
            while dq and dq[0] < cutoff:
                dq.popleft()
            out_recent_30d[q_idx] = float(len(dq))

        s_n = seller_count.get(s_id, 0)
        r_n = route_count.get(r_key, 0)
        out_seller_cnt[q_idx] = float(s_n)
        out_route_cnt[q_idx] = float(r_n)

        if global_count > 0:
            global_prior = global_late_sum / global_count
            out_seller_rate[q_idx] = (
                seller_late_sum.get(s_id, 0) + seller_smoothing_m * global_prior
            ) / (s_n + seller_smoothing_m)
            out_route_rate[q_idx] = (
                route_late_sum.get(r_key, 0) + route_smoothing_m * global_prior
            ) / (r_n + route_smoothing_m)

        if s_n > 0:
            med = _median_from_sorted(seller_durations[s_id])
            out_seller_med[q_idx] = med
            out_est_slack[q_idx] = float(est_days[q_idx]) - med

    return pd.DataFrame(
        {
            "seller_hist_late_rate": out_seller_rate,
            "seller_hist_delivered_count": out_seller_cnt,
            "route_hist_late_rate": out_route_rate,
            "route_hist_delivered_count": out_route_cnt,
            "seller_recent_delivered_30d": out_recent_30d,
            "seller_hist_median_delivery_days": out_seller_med,
            "est_slack_vs_seller_typical": out_est_slack,
        },
        index=raw_df.index,
    )


def build_phase3b_features(
    raw_df: pd.DataFrame,
    *,
    mode: HistoryMode = "train_only",
    train_order_ids: set[str] | None = None,
    feature_columns: Sequence[str] = PHASE3B_FEATURE_COLUMNS,
) -> pd.DataFrame:
    """Assemble full Phase 3b feature matrix (base + calendar + causal history)."""
    assert_no_leakage(feature_columns)
    base = build_features(raw_df, FEATURE_COLUMNS)
    cal = add_calendar_and_holiday_features(raw_df)
    hist = compute_causal_historical_features(
        raw_df,
        mode=mode,
        train_order_ids=train_order_ids,
    )
    combined = pd.concat([base, cal, hist], axis=1)
    return combined.loc[:, list(feature_columns)].copy()
