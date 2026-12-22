"""Smoke and determinism tests for the Phase 3 ML training and prediction pipeline."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.ml.features import build_features
from src.ml.predict import load_model_bundle, predict_single
from src.ml.train import train_from_dataframe


def _make_synthetic_dataset(n_rows: int = 160) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    timestamps = pd.date_range("2018-01-01", periods=n_rows, freq="6h")
    est_days = rng.uniform(5.0, 28.0, size=n_rows)
    distance_shift = rng.uniform(-10.0, 10.0, size=n_rows)
    is_late = ((est_days < 13.0) & (distance_shift > -3.0)).astype(int)
    # Flip a few labels deterministically so both classes exist in every split.
    is_late[::11] = 1
    is_late[::7] = 0

    return pd.DataFrame(
        {
            "order_id": [f"o_{i:04d}" for i in range(n_rows)],
            "order_purchase_timestamp": timestamps,
            "order_estimated_delivery_date": timestamps + pd.to_timedelta(est_days, unit="D"),
            "is_late": is_late,
            "total_price": rng.uniform(20.0, 400.0, size=n_rows),
            "total_freight": rng.uniform(8.0, 60.0, size=n_rows),
            "num_items": rng.integers(1, 4, size=n_rows).astype(float),
            "num_distinct_products": rng.integers(1, 3, size=n_rows).astype(float),
            "num_sellers": rng.integers(1, 2, size=n_rows).astype(float),
            "total_weight_g": rng.uniform(100.0, 5000.0, size=n_rows),
            "max_weight_g": rng.uniform(100.0, 3000.0, size=n_rows),
            "total_volume_cm3": rng.uniform(500.0, 30000.0, size=n_rows),
            "avg_photos_qty": rng.uniform(1.0, 5.0, size=n_rows),
            "primary_category": rng.choice(["health_beauty", "toys", "auto"], size=n_rows),
            "customer_state": rng.choice(["SP", "RJ", "MG"], size=n_rows),
            "seller_state": rng.choice(["SP", "PR"], size=n_rows),
            "customer_lat": -23.5 + distance_shift * 0.1,
            "customer_lng": -46.6 + distance_shift * 0.1,
            "seller_lat": -23.5,
            "seller_lng": -46.6,
            "primary_payment_type": rng.choice(["credit_card", "boleto"], size=n_rows),
            "max_installments": rng.integers(1, 10, size=n_rows).astype(float),
            "total_payment_value": rng.uniform(30.0, 460.0, size=n_rows),
        }
    )


def test_training_pipeline_artifacts_and_determinism(tmp_path: Path) -> None:
    df = _make_synthetic_dataset()
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    eval_a, meta_a = train_from_dataframe(df, output_dir=dir_a, fast=True)
    train_from_dataframe(df, output_dir=dir_b, fast=True)

    eval_json_a = (dir_a / "evaluation.json").read_text(encoding="utf-8")
    eval_json_b = (dir_b / "evaluation.json").read_text(encoding="utf-8")
    assert eval_json_a == eval_json_b

    expected_models = {
        "naive_always_on_time",
        "logreg_unweighted",
        "logreg_weighted",
        "xgboost_unweighted",
        "xgboost_weighted",
    }
    assert set(eval_a["validation_with_estimated_delivery_days"].keys()) == expected_models
    assert set(eval_a["validation_without_estimated_delivery_days"].keys()) == expected_models
    assert "precision_at_50_recall" in eval_a["test_final_selected_model"]
    assert "calibration_curve" in eval_a["test_final_selected_model"]
    cal = eval_a["test_final_selected_model"]["calibration_curve"]
    assert len(cal["bin_counts"]) == len(cal["mean_predicted_prob"])
    assert sum(cal["bin_counts"]) == eval_a["test_final_selected_model"]["n_samples"]
    assert "confusion_matrix" in eval_a["test_final_selected_model"]
    assert len(eval_a["feature_importance_top_20"]) > 0
    assert (dir_a / "late_delivery_model.joblib").is_file()

    meta_disk = json.loads((dir_a / "metadata.json").read_text(encoding="utf-8"))
    assert meta_disk["selected_model"] == meta_a["selected_model"]

    bundle = load_model_bundle(dir_a / "late_delivery_model.joblib")
    sample_features = build_features(df.iloc[[0]]).iloc[0].to_dict()
    pred = predict_single(bundle, sample_features)
    assert pred["prediction"] in (0, 1)
    assert 0.0 <= pred["probability"] <= 1.0
    assert pred["threshold"] == bundle.threshold
    assert pred["model_version"] == bundle.model_version
