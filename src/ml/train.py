"""Train, compare on validation, evaluate once on test, and persist late-delivery models."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from src.common.config import REPO_ROOT, Settings, get_settings
from src.common.logging import get_logger
from src.ml.evaluate import (
    compute_metrics,
    evaluate_naive_baseline,
    extract_feature_importance,
    find_best_f1_threshold,
)
from src.ml.features import (
    FEATURE_COLUMNS,
    LEAKAGE_COLUMNS,
    TARGET_COL,
    TIMESTAMP_COL,
    build_features,
    build_preprocessor,
    chronological_split,
    load_raw_dataset,
)

logger = get_logger(__name__)

MODEL_VERSION = "v1.0.0"
RANDOM_STATE = 42


def _make_candidates(
    feature_columns: Sequence[str],
    scale_pos_weight: float,
    *,
    fast: bool = False,
) -> dict[str, Pipeline]:
    """Construct unweighted and class-weighted Logistic Regression and XGBoost pipelines."""
    n_estimators = 40 if fast else 300
    max_depth = 3 if fast else 5

    return {
        "logreg_unweighted": Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(feature_columns, scale_numeric=True)),
                (
                    "model",
                    LogisticRegression(
                        max_iter=1000,
                        random_state=RANDOM_STATE,
                    ),
                ),
            ]
        ),
        "logreg_weighted": Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(feature_columns, scale_numeric=True)),
                (
                    "model",
                    LogisticRegression(
                        class_weight="balanced",
                        max_iter=1000,
                        random_state=RANDOM_STATE,
                    ),
                ),
            ]
        ),
        "xgboost_unweighted": Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(feature_columns, scale_numeric=False)),
                (
                    "model",
                    XGBClassifier(
                        n_estimators=n_estimators,
                        max_depth=max_depth,
                        learning_rate=0.05,
                        subsample=0.8,
                        colsample_bytree=0.8,
                        eval_metric="logloss",
                        tree_method="hist",
                        n_jobs=1,
                        random_state=RANDOM_STATE,
                    ),
                ),
            ]
        ),
        "xgboost_weighted": Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(feature_columns, scale_numeric=False)),
                (
                    "model",
                    XGBClassifier(
                        n_estimators=n_estimators,
                        max_depth=max_depth,
                        learning_rate=0.05,
                        subsample=0.8,
                        colsample_bytree=0.8,
                        scale_pos_weight=scale_pos_weight,
                        eval_metric="logloss",
                        tree_method="hist",
                        n_jobs=1,
                        random_state=RANDOM_STATE,
                    ),
                ),
            ]
        ),
    }


def _describe_split(df: pd.DataFrame) -> dict[str, Any]:
    ts = pd.to_datetime(df[TIMESTAMP_COL])
    y = df[TARGET_COL].to_numpy(dtype=int)
    return {
        "n_rows": int(len(df)),
        "positive_count": int(np.sum(y)),
        "positive_rate": round(float(np.mean(y)), 6),
        "start_date": ts.min().strftime("%Y-%m-%d %H:%M:%S"),
        "end_date": ts.max().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _evaluate_candidates_on_validation(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    feature_columns: Sequence[str],
    *,
    fast: bool = False,
) -> tuple[dict[str, Pipeline], dict[str, dict[str, Any]]]:
    x_train = build_features(train_df, feature_columns)
    y_train = train_df[TARGET_COL].to_numpy(dtype=int)
    x_val = build_features(val_df, feature_columns)
    y_val = val_df[TARGET_COL].to_numpy(dtype=int)

    n_pos = int(np.sum(y_train == 1))
    n_neg = int(np.sum(y_train == 0))
    scale_pos_weight = float(n_neg / n_pos) if n_pos > 0 else 1.0

    pipelines = _make_candidates(feature_columns, scale_pos_weight, fast=fast)
    results: dict[str, dict[str, Any]] = {
        "naive_always_on_time": evaluate_naive_baseline(y_val),
    }

    for name, pipeline in pipelines.items():
        pipeline.fit(x_train, y_train)
        val_prob = pipeline.predict_proba(x_val)[:, 1]
        best_threshold, _ = find_best_f1_threshold(y_val, val_prob)
        results[name] = compute_metrics(y_val, val_prob, threshold=best_threshold)

    return pipelines, results


def select_best_model(validation_results: dict[str, dict[str, Any]]) -> str:
    """Select the best non-naive model by validation PR-AUC, tie-breaking by F1 and name."""
    candidates = [
        (name, metrics)
        for name, metrics in validation_results.items()
        if name != "naive_always_on_time"
    ]
    best_name, _ = max(
        candidates,
        key=lambda item: (item[1]["pr_auc"], item[1]["f1"], item[0]),
    )
    return best_name


def train_from_dataframe(
    raw_df: pd.DataFrame,
    output_dir: Path,
    *,
    fast: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run full chronological train/val/test workflow and write deterministic artifacts."""
    train_df, val_df, test_df = chronological_split(raw_df, train_frac=0.70, val_frac=0.15)
    split_summary = {
        "train": _describe_split(train_df),
        "validation": _describe_split(val_df),
        "test": _describe_split(test_df),
    }
    logger.info("Split sizes: %s", {k: v["n_rows"] for k, v in split_summary.items()})

    # Full purchase-time feature set (with estimated_delivery_days).
    full_features = list(FEATURE_COLUMNS)
    full_pipelines, full_val_results = _evaluate_candidates_on_validation(
        train_df, val_df, full_features, fast=fast
    )

    # Validation-only ablation without estimated_delivery_days.
    no_est_features = [col for col in full_features if col != "estimated_delivery_days"]
    _, no_est_val_results = _evaluate_candidates_on_validation(
        train_df, val_df, no_est_features, fast=fast
    )

    selected_name = select_best_model(full_val_results)
    selected_pipeline = full_pipelines[selected_name]
    selected_threshold = float(full_val_results[selected_name]["threshold"])

    # Touch the holdout test set ONCE for final reporting of the selected model.
    x_test = build_features(test_df, full_features)
    y_test = test_df[TARGET_COL].to_numpy(dtype=int)
    test_prob = selected_pipeline.predict_proba(x_test)[:, 1]
    test_metrics = compute_metrics(y_test, test_prob, threshold=selected_threshold)
    test_naive = evaluate_naive_baseline(y_test)
    feature_importance = extract_feature_importance(selected_pipeline, top_n=20)

    # evaluation.json is strictly deterministic (no timestamps or random run IDs).
    evaluation: dict[str, Any] = {
        "model_version": MODEL_VERSION,
        "random_state": RANDOM_STATE,
        "selection_metric": "validation_pr_auc",
        "selected_model": selected_name,
        "selected_threshold": selected_threshold,
        "splits": split_summary,
        "validation_with_estimated_delivery_days": full_val_results,
        "validation_without_estimated_delivery_days": no_est_val_results,
        "test_final_selected_model": test_metrics,
        "test_naive_baseline": test_naive,
        "feature_importance_top_20": feature_importance,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "late_delivery_model.joblib"
    eval_path = output_dir / "evaluation.json"
    meta_path = output_dir / "metadata.json"

    joblib.dump(selected_pipeline, model_path)
    eval_path.write_text(json.dumps(evaluation, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    metadata: dict[str, Any] = {
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "selected_model": selected_name,
        "selected_threshold": selected_threshold,
        "random_state": RANDOM_STATE,
        "feature_columns": full_features,
        "excluded_leakage_columns": sorted(LEAKAGE_COLUMNS),
        "splits": split_summary,
        "validation_metrics": full_val_results[selected_name],
        "test_metrics": test_metrics,
    }
    meta_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    logger.info(
        "Selected=%s threshold=%.4f val_pr_auc=%.4f test_pr_auc=%.4f test_roc_auc=%.4f",
        selected_name,
        selected_threshold,
        full_val_results[selected_name]["pr_auc"],
        test_metrics["pr_auc"],
        test_metrics["roc_auc"],
    )
    return evaluation, metadata


def train_and_save(settings: Settings | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load training data from PostgreSQL, run training, and persist artifacts to models/."""
    cfg = settings or get_settings()
    raw_df = load_raw_dataset(cfg)
    output_dir = cfg.model_path.parent if cfg.model_path.suffix else (REPO_ROOT / "models")
    return train_from_dataframe(raw_df, output_dir=output_dir, fast=False)


def main() -> None:
    """CLI entrypoint for `python -m src.ml.train`."""
    evaluation, _ = train_and_save()
    print(f"Selected model: {evaluation['selected_model']}")
    print(f"Threshold (val max-F1): {evaluation['selected_threshold']}")
    print(f"Test ROC-AUC: {evaluation['test_final_selected_model']['roc_auc']}")
    print(f"Test PR-AUC: {evaluation['test_final_selected_model']['pr_auc']}")
    print(f"Test F1: {evaluation['test_final_selected_model']['f1']}")


if __name__ == "__main__":
    main()
