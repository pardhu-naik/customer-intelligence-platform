"""Anti-leakage proof tests and unit tests for Phase 3b features and cost threshold."""

import numpy as np
import pandas as pd
import pytest

from src.ml.features import LEAKAGE_COLUMNS, assert_no_leakage
from src.ml.phase3b_features import (
    PHASE3B_FEATURE_COLUMNS,
    add_calendar_and_holiday_features,
    build_phase3b_features,
    compute_causal_historical_features,
)
from src.ml.phase3b_train import find_cost_optimal_threshold


def _make_orders() -> pd.DataFrame:
    # o1: purchased Jan 1, delivered Jan 10 (late=0, actual=9d)
    # o2: purchased Jan 5 (BEFORE o1 was delivered!), delivered Jan 20 (late=1, actual=15d)
    # o3: purchased Jan 12 (AFTER o1 delivered Jan 10, BEFORE o2 delivered Jan 20), delivered Jan 18
    # o4: purchased Jan 25 (AFTER o1, o2, o3 delivered), delivered Jan 30
    return pd.DataFrame(
        [
            {
                "order_id": "o1",
                "order_purchase_timestamp": "2017-01-01 10:00:00",
                "order_delivered_customer_date": "2017-01-10 10:00:00",
                "order_estimated_delivery_date": "2017-01-15 10:00:00",
                "is_late": 0,
                "total_price": 100.0,
                "total_freight": 20.0,
                "num_items": 1.0,
                "num_distinct_products": 1.0,
                "num_sellers": 1.0,
                "total_weight_g": 500.0,
                "max_weight_g": 500.0,
                "total_volume_cm3": 1000.0,
                "avg_photos_qty": 2.0,
                "primary_category": "toys",
                "primary_seller_id": "s1",
                "customer_state": "RJ",
                "seller_state": "SP",
                "customer_lat": -22.9068,
                "customer_lng": -43.1729,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": "credit_card",
                "max_installments": 2.0,
                "total_payment_value": 120.0,
            },
            {
                "order_id": "o2",
                "order_purchase_timestamp": "2017-01-05 10:00:00",
                "order_delivered_customer_date": "2017-01-20 10:00:00",
                "order_estimated_delivery_date": "2017-01-18 10:00:00",
                "is_late": 1,
                "total_price": 100.0,
                "total_freight": 20.0,
                "num_items": 1.0,
                "num_distinct_products": 1.0,
                "num_sellers": 1.0,
                "total_weight_g": 500.0,
                "max_weight_g": 500.0,
                "total_volume_cm3": 1000.0,
                "avg_photos_qty": 2.0,
                "primary_category": "toys",
                "primary_seller_id": "s1",
                "customer_state": "RJ",
                "seller_state": "SP",
                "customer_lat": -22.9068,
                "customer_lng": -43.1729,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": "credit_card",
                "max_installments": 2.0,
                "total_payment_value": 120.0,
            },
            {
                "order_id": "o3",
                "order_purchase_timestamp": "2017-01-12 10:00:00",
                "order_delivered_customer_date": "2017-01-18 10:00:00",
                "order_estimated_delivery_date": "2017-01-22 10:00:00",
                "is_late": 0,
                "total_price": 100.0,
                "total_freight": 20.0,
                "num_items": 1.0,
                "num_distinct_products": 1.0,
                "num_sellers": 1.0,
                "total_weight_g": 500.0,
                "max_weight_g": 500.0,
                "total_volume_cm3": 1000.0,
                "avg_photos_qty": 2.0,
                "primary_category": "toys",
                "primary_seller_id": "s1",
                "customer_state": "RJ",
                "seller_state": "SP",
                "customer_lat": -22.9068,
                "customer_lng": -43.1729,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": "credit_card",
                "max_installments": 2.0,
                "total_payment_value": 120.0,
            },
            {
                "order_id": "o4",
                "order_purchase_timestamp": "2017-01-25 10:00:00",
                "order_delivered_customer_date": "2017-01-30 10:00:00",
                "order_estimated_delivery_date": "2017-02-04 10:00:00",
                "is_late": 0,
                "total_price": 100.0,
                "total_freight": 20.0,
                "num_items": 1.0,
                "num_distinct_products": 1.0,
                "num_sellers": 1.0,
                "total_weight_g": 500.0,
                "max_weight_g": 500.0,
                "total_volume_cm3": 1000.0,
                "avg_photos_qty": 2.0,
                "primary_category": "toys",
                "primary_seller_id": "s1",
                "customer_state": "RJ",
                "seller_state": "SP",
                "customer_lat": -22.9068,
                "customer_lng": -43.1729,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": "credit_card",
                "max_installments": 2.0,
                "total_payment_value": 120.0,
            },
        ]
    )


def test_phase3b_feature_list_blocks_leakage_columns() -> None:
    assert_no_leakage(PHASE3B_FEATURE_COLUMNS)
    assert set(PHASE3B_FEATURE_COLUMNS).isdisjoint(LEAKAGE_COLUMNS)
    assert "primary_seller_id" not in PHASE3B_FEATURE_COLUMNS


def test_historical_features_use_only_orders_delivered_before_purchase() -> None:
    df = _make_orders()
    hist = compute_causal_historical_features(df, mode="causal_expanding")

    # o1 (Jan 1): nothing delivered before Jan 1.
    assert hist.loc[0, "seller_hist_delivered_count"] == 0.0
    assert np.isnan(hist.loc[0, "seller_hist_late_rate"])
    assert np.isnan(hist.loc[0, "seller_hist_median_delivery_days"])

    # o2 (Jan 5): o1 wasn't delivered until Jan 10, so o2 MUST still see 0 history!
    assert hist.loc[1, "seller_hist_delivered_count"] == 0.0
    assert hist.loc[1, "route_hist_delivered_count"] == 0.0
    assert hist.loc[1, "seller_recent_delivered_30d"] == 0.0
    assert np.isnan(hist.loc[1, "seller_hist_median_delivery_days"])

    # o3 (Jan 12): ONLY o1 (delivered Jan 10, actual=9d, late=0) is visible.
    assert hist.loc[2, "seller_hist_delivered_count"] == 1.0
    assert hist.loc[2, "seller_recent_delivered_30d"] == 1.0
    assert hist.loc[2, "seller_hist_median_delivery_days"] == pytest.approx(9.0)
    # o3 estimated_delivery_days = 10.0 -> slack = 10.0 - 9.0 = 1.0
    assert hist.loc[2, "est_slack_vs_seller_typical"] == pytest.approx(1.0)
    assert hist.loc[2, "seller_hist_late_rate"] == pytest.approx(0.0)

    # o4 (Jan 25): o1 (9d, 0), o3 (6d, 0), o2 (15d, 1) all delivered before Jan 25.
    assert hist.loc[3, "seller_hist_delivered_count"] == 3.0
    assert hist.loc[3, "seller_recent_delivered_30d"] == 3.0
    assert hist.loc[3, "seller_hist_median_delivery_days"] == pytest.approx(9.0)
    # Global prior = 1/3; smoothed seller rate = (1 + 10*(1/3)) / (3 + 10) = 13/39 = 1/3.
    assert hist.loc[3, "seller_hist_late_rate"] == pytest.approx(1.0 / 3.0)


def test_mutating_self_or_future_labels_does_not_change_features() -> None:
    base_df = _make_orders()
    poisoned_df = base_df.copy()
    # Flip labels and delivery dates of o2, o3, o4 (all delivered AFTER o3's purchase on Jan 12).
    poisoned_df.loc[1, "is_late"] = 0
    poisoned_df.loc[1, "order_delivered_customer_date"] = "2017-01-29 10:00:00"
    poisoned_df.loc[2, "is_late"] = 1
    poisoned_df.loc[2, "order_delivered_customer_date"] = "2017-02-28 10:00:00"
    poisoned_df.loc[3, "is_late"] = 1

    base_feat = build_phase3b_features(base_df, mode="causal_expanding")
    poison_feat = build_phase3b_features(poisoned_df, mode="causal_expanding")

    # o1, o2, and o3 MUST be bit-for-bit identical despite poisoned self/future outcomes.
    pd.testing.assert_frame_equal(base_feat.iloc[:3], poison_feat.iloc[:3])


def test_train_only_mode_ignores_all_val_and_test_outcomes() -> None:
    base_df = _make_orders()
    train_ids = {"o1", "o2"}

    poisoned_df = base_df.copy()
    poisoned_df.loc[2:, "is_late"] = 1
    poisoned_df.loc[2, "order_delivered_customer_date"] = "2017-01-13 00:00:00"

    base_hist = compute_causal_historical_features(
        base_df, mode="train_only", train_order_ids=train_ids
    )
    poison_hist = compute_causal_historical_features(
        poisoned_df, mode="train_only", train_order_ids=train_ids
    )
    pd.testing.assert_frame_equal(base_hist, poison_hist)
    # o4 sees o1 and o2 (train), NEVER o3 (val/test).
    assert base_hist.loc[3, "seller_hist_delivered_count"] == 2.0


def test_holiday_and_week_features_exact_values() -> None:
    df = pd.DataFrame(
        {
            "order_purchase_timestamp": [
                "2017-11-24 12:00:00",  # Exact Black Friday 2017
                "2017-11-27 12:00:00",  # 3 days after Black Friday
                "2018-07-10 12:00:00",  # Not within 7 days of listed holidays
            ]
        }
    )
    cal = add_calendar_and_holiday_features(df)
    assert cal.loc[0, "days_to_black_friday"] == 0.0
    assert cal.loc[0, "days_to_nearest_holiday"] == 0.0
    assert cal.loc[0, "is_holiday_window_7d"] == 1.0
    assert cal.loc[1, "days_to_black_friday"] == 3.0
    assert cal.loc[1, "is_holiday_window_7d"] == 1.0
    assert cal.loc[2, "is_holiday_window_7d"] == 0.0
    assert -1.0 <= cal.loc[0, "purchase_week_sin"] <= 1.0
    assert -1.0 <= cal.loc[0, "purchase_week_cos"] <= 1.0


def test_find_cost_optimal_threshold_matches_exact_grid() -> None:
    y_true = np.array([0, 0, 0, 1, 1])
    y_prob = np.array([0.05, 0.15, 0.25, 0.20, 0.80])
    # At thr=0.20: pred=[0,0,1,1,1] -> fp=1, fn=0 -> cost=1*1 + 5*0 = 1.0
    # At thr=0.80: pred=[0,0,0,0,1] -> fp=0, fn=1 -> cost=5.0
    # At thr=0.25: pred=[0,0,1,0,1] -> fp=1, fn=1 -> cost=6.0
    thr, cost = find_cost_optimal_threshold(y_true, y_prob, cost_fp=1.0, cost_fn=5.0)
    assert cost == pytest.approx(1.0)
    assert 0.15 < thr <= 0.20
