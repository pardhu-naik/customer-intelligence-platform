"""Unit tests for Phase 3 purchase-time feature engineering and chronological splitting."""

import numpy as np
import pandas as pd
import pytest

from src.ml.features import (
    FEATURE_COLUMNS,
    LEAKAGE_COLUMNS,
    assert_no_leakage,
    build_features,
    build_preprocessor,
    chronological_split,
    haversine_km,
)


def _sample_raw_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "order_id": "o1",
                "order_purchase_timestamp": "2018-01-01 08:30:00",
                "order_estimated_delivery_date": "2018-01-11 08:30:00",
                "is_late": 0,
                "total_price": 100.0,
                "total_freight": 20.0,
                "num_items": 1.0,
                "num_distinct_products": 1.0,
                "num_sellers": 1.0,
                "total_weight_g": 500.0,
                "max_weight_g": 500.0,
                "total_volume_cm3": 2000.0,
                "avg_photos_qty": 2.0,
                "primary_category": "health_beauty",
                "customer_state": "SP",
                "seller_state": "SP",
                "customer_lat": -23.5505,
                "customer_lng": -46.6333,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": "credit_card",
                "max_installments": 3.0,
                "total_payment_value": 120.0,
                # Leakage columns present in raw source must never appear in X.
                "order_delivered_customer_date": "2018-01-05 10:00:00",
                "review_score": 5,
            },
            {
                "order_id": "o2",
                "order_purchase_timestamp": "2018-01-02 14:15:00",
                "order_estimated_delivery_date": "2018-01-22 14:15:00",
                "is_late": 1,
                "total_price": 0.0,
                "total_freight": 15.0,
                "num_items": 2.0,
                "num_distinct_products": 2.0,
                "num_sellers": 2.0,
                "total_weight_g": np.nan,
                "max_weight_g": np.nan,
                "total_volume_cm3": np.nan,
                "avg_photos_qty": np.nan,
                "primary_category": None,
                "customer_state": "RJ",
                "seller_state": "SP",
                "customer_lat": np.nan,
                "customer_lng": np.nan,
                "seller_lat": -23.5505,
                "seller_lng": -46.6333,
                "primary_payment_type": None,
                "max_installments": np.nan,
                "total_payment_value": np.nan,
                "order_delivered_customer_date": "2018-01-25 10:00:00",
                "review_score": 1,
            },
        ]
    )


def test_feature_columns_contain_no_leakage() -> None:
    assert_no_leakage(FEATURE_COLUMNS)
    assert set(FEATURE_COLUMNS).isdisjoint(LEAKAGE_COLUMNS)
    for forbidden in ("order_delivered_customer_date", "review_score", "is_late"):
        with pytest.raises(ValueError, match="Leakage columns"):
            assert_no_leakage([*FEATURE_COLUMNS, forbidden])


def test_haversine_km_zero_and_known_distance() -> None:
    same = haversine_km(
        np.array([-23.5505]),
        np.array([-46.6333]),
        np.array([-23.5505]),
        np.array([-46.6333]),
    )
    assert same[0] == pytest.approx(0.0, abs=1e-6)

    # Sao Paulo to Rio de Janeiro is roughly 355-365 km great-circle.
    sp_to_rj = haversine_km(
        np.array([-23.5505]),
        np.array([-46.6333]),
        np.array([-22.9068]),
        np.array([-43.1729]),
    )
    assert 350.0 <= sp_to_rj[0] <= 370.0


def test_build_features_expected_values_and_no_leakage_columns() -> None:
    raw = _sample_raw_df()
    features = build_features(raw)
    assert list(features.columns) == list(FEATURE_COLUMNS)
    assert set(features.columns).isdisjoint(LEAKAGE_COLUMNS)

    assert features.loc[0, "freight_ratio"] == pytest.approx(0.2)
    assert np.isnan(features.loc[1, "freight_ratio"])
    assert features.loc[0, "same_state"] == 1.0
    assert features.loc[1, "same_state"] == 0.0
    assert features.loc[0, "seller_customer_distance_km"] == pytest.approx(0.0, abs=1e-6)
    assert np.isnan(features.loc[1, "seller_customer_distance_km"])
    assert features.loc[0, "estimated_delivery_days"] == pytest.approx(10.0)
    assert features.loc[1, "estimated_delivery_days"] == pytest.approx(20.0)
    assert features.loc[0, "purchase_month"] == 1.0
    assert features.loc[0, "purchase_hour"] == 8.0
    assert features.loc[1, "primary_category"] == "unknown"


def _to_dense(matrix) -> np.ndarray:
    return matrix.toarray() if hasattr(matrix, "toarray") else np.asarray(matrix)


def test_preprocessor_handles_missing_and_unseen_categories_without_nans() -> None:
    raw = _sample_raw_df()
    features = build_features(raw)
    prep = build_preprocessor(FEATURE_COLUMNS, scale_numeric=True)
    transformed_train = prep.fit_transform(features)
    assert np.isnan(_to_dense(transformed_train)).sum() == 0

    unseen = features.copy()
    unseen["primary_category"] = "brand_new_category"
    unseen["total_weight_g"] = np.nan
    transformed_unseen = prep.transform(unseen)
    assert np.isnan(_to_dense(transformed_unseen)).sum() == 0


def test_chronological_split_is_ordered_and_disjoint() -> None:
    df = pd.DataFrame(
        {
            "order_id": [f"o{i}" for i in range(100)],
            "order_purchase_timestamp": pd.date_range("2018-01-01", periods=100, freq="D"),
            "is_late": [i % 10 == 0 for i in range(100)],
        }
    )
    shuffled = df.sample(frac=1.0, random_state=7).reset_index(drop=True)
    train_df, val_df, test_df = chronological_split(shuffled, train_frac=0.70, val_frac=0.15)

    assert len(train_df) == 70
    assert len(val_df) == 15
    assert len(test_df) == 15
    assert train_df["order_purchase_timestamp"].max() < val_df["order_purchase_timestamp"].min()
    assert val_df["order_purchase_timestamp"].max() < test_df["order_purchase_timestamp"].min()
    assert set(train_df["order_id"]).isdisjoint(val_df["order_id"])
    assert set(val_df["order_id"]).isdisjoint(test_df["order_id"])
