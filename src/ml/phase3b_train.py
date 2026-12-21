"""Phase 3b leakage-free experiment runner comparing candidate feature sets & models.

Saves artifacts under models/experiments/phase3b/ so the active Phase 3 serving model
in models/late_delivery_model.joblib stays untouched until promotion is approved.
"""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from src.common.config import REPO_ROOT, Settings, get_settings
from src.common.logging import get_logger
from src.ml.evaluate import (
    compute_metrics,
    evaluate_naive_baseline,
    extract_feature_importance,
)
from src.ml.features import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    ID_COL,
    TARGET_COL,
    TIMESTAMP_COL,
    assert_no_leakage,
    build_features,
    chronological_split,
)
from src.ml.phase3b_features import (
    PHASE3B_FEATURE_COLUMNS,
    PHASE3B_NUMERIC_FEATURES,
    build_phase3b_features,
    load_phase3b_raw_dataset,
)

logger = get_logger(__name__)

EXPERIMENT_VERSION = "v1.1.0-exp-phase3b"
RANDOM_STATE = 42

# Stated cost ratio: missing a late delivery (FN) costs 5x a false alarm (FP).
# Grounded in Phase 2 Q5 (late orders cause 7.0x higher 1-star review rate and -1.727 stars),
# whereas flagging an order triggers a low-cost proactive ETA notification.
COST_FP = 1.0
COST_FN = 5.0


def find_cost_optimal_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    cost_fp: float = COST_FP,
    cost_fn: float = COST_FN,
) -> tuple[float, float]:
    """Find probability threshold minimizing cost_fp * FP + cost_fn * FN."""
    y_t = np.asarray(y_true, dtype=int)
    y_p = np.asarray(y_prob, dtype=float)
    candidates = np.unique(np.concatenate([np.array([0.0, 1.0]), y_p]))
    # Guard against huge candidate arrays while keeping exact grid density.
    if len(candidates) > 500:
        candidates = np.quantile(candidates, np.linspace(0.0, 1.0, 500))

    best_thr = 0.5
    best_cost = float("inf")
    for thr in candidates:
        pred = y_p >= thr
        fp = int(np.sum(pred & (y_t == 0)))
        fn = int(np.sum((~pred) & (y_t == 1)))
        cost = cost_fp * fp + cost_fn * fn
        if cost < best_cost:
            best_cost = cost
            best_thr = float(thr)
    return round(best_thr, 6), round(best_cost, 2)


def _cost_for_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
    *,
    cost_fp: float = COST_FP,
    cost_fn: float = COST_FN,
) -> dict[str, Any]:
    y_t = np.asarray(y_true, dtype=int)
    pred = np.asarray(y_prob, dtype=float) >= threshold
    fp = int(np.sum(pred & (y_t == 0)))
    fn = int(np.sum((~pred) & (y_t == 1)))
    total_cost = cost_fp * fp + cost_fn * fn
    return {
        "cost_fp": cost_fp,
        "cost_fn": cost_fn,
        "fp": fp,
        "fn": fn,
        "total_cost": round(total_cost, 2),
        "cost_per_order": round(total_cost / max(1, len(y_t)), 4),
    }


def _build_preprocessor_for(
    feature_columns: Sequence[str],
    *,
    scale_numeric: bool,
) -> ColumnTransformer:
    assert_no_leakage(feature_columns)
    num_cols = [c for c in feature_columns if c in PHASE3B_NUMERIC_FEATURES]
    cat_cols = [c for c in feature_columns if c in CATEGORICAL_FEATURES]

    num_steps: list[tuple[str, object]] = [("imputer", SimpleImputer(strategy="median"))]
    if scale_numeric:
        num_steps.append(("scaler", StandardScaler()))

    cat_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
            ("encoder", OneHotEncoder(handle_unknown="ignore")),
        ]
    )

    transformers: list[tuple[str, object, list[str]]] = []
    if num_cols:
        transformers.append(("num", Pipeline(steps=num_steps), num_cols))
    if cat_cols:
        transformers.append(("cat", cat_pipe, cat_cols))
    return ColumnTransformer(transformers=transformers, remainder="drop")


def _make_model_pipeline(
    kind: str,
    feature_columns: Sequence[str],
    scale_pos_weight: float,
    *,
    fast: bool = False,
) -> Pipeline:
    n_est = 40 if fast else 300
    max_depth = 3 if fast else 5

    if kind == "logreg_unweighted":
        return Pipeline(
            [
                ("preprocessor", _build_preprocessor_for(feature_columns, scale_numeric=True)),
                ("model", LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)),
            ]
        )
    if kind == "logreg_weighted":
        return Pipeline(
            [
                ("preprocessor", _build_preprocessor_for(feature_columns, scale_numeric=True)),
                (
                    "model",
                    LogisticRegression(
                        class_weight="balanced", max_iter=1000, random_state=RANDOM_STATE
                    ),
                ),
            ]
        )
    if kind == "xgboost_unweighted":
        return Pipeline(
            [
                ("preprocessor", _build_preprocessor_for(feature_columns, scale_numeric=False)),
                (
                    "model",
                    XGBClassifier(
                        n_estimators=n_est,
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
        )
    if kind == "xgboost_weighted":
        return Pipeline(
            [
                ("preprocessor", _build_preprocessor_for(feature_columns, scale_numeric=False)),
                (
                    "model",
                    XGBClassifier(
                        n_estimators=n_est,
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
        )
    raise ValueError(f"Unknown model kind: {kind}")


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


def run_phase3b_experiments(
    raw_df: pd.DataFrame,
    output_dir: Path,
    *,
    cost_fp: float = COST_FP,
    cost_fn: float = COST_FN,
    fast: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run all Phase 3b experiments on validation, touch test ONCE for the winner."""
    train_df, val_df, test_df = chronological_split(raw_df, train_frac=0.70, val_frac=0.15)
    train_ids = set(train_df[ID_COL].astype(str))
    val_ids = set(val_df[ID_COL].astype(str))
    test_ids = set(test_df[ID_COL].astype(str))

    ordered = raw_df.sort_values([TIMESTAMP_COL, ID_COL], kind="mergesort").reset_index(drop=True)
    is_train = ordered[ID_COL].astype(str).isin(train_ids).to_numpy()
    is_val = ordered[ID_COL].astype(str).isin(val_ids).to_numpy()
    is_test = ordered[ID_COL].astype(str).isin(test_ids).to_numpy()

    y_all = ordered[TARGET_COL].to_numpy(dtype=int)
    y_train, y_val, y_test = y_all[is_train], y_all[is_val], y_all[is_test]

    n_pos = int(np.sum(y_train == 1))
    n_neg = int(np.sum(y_train == 0))
    scale_pos_weight = float(n_neg / n_pos) if n_pos > 0 else 1.0

    # Precompute the 3 feature matrices cleanly.
    x_base_all = build_features(ordered, FEATURE_COLUMNS)
    x_train_hist_all = build_phase3b_features(ordered, mode="train_only", train_order_ids=train_ids)
    x_exp_hist_all = build_phase3b_features(ordered, mode="causal_expanding")

    feature_sets: dict[str, tuple[pd.DataFrame, Sequence[str]]] = {
        "phase3_base": (x_base_all, FEATURE_COLUMNS),
        "phase3b_train_only": (x_train_hist_all, PHASE3B_FEATURE_COLUMNS),
        "phase3b_expanding": (x_exp_hist_all, PHASE3B_FEATURE_COLUMNS),
    }

    experiment_specs = [
        ("baseline_logreg_unweighted", "phase3_base", "logreg_unweighted"),
        ("baseline_xgboost_unweighted", "phase3_base", "xgboost_unweighted"),
        ("p3b_train_only_logreg_unweighted", "phase3b_train_only", "logreg_unweighted"),
        ("p3b_train_only_logreg_weighted", "phase3b_train_only", "logreg_weighted"),
        ("p3b_train_only_xgboost_unweighted", "phase3b_train_only", "xgboost_unweighted"),
        ("p3b_train_only_xgboost_weighted", "phase3b_train_only", "xgboost_weighted"),
        ("p3b_expanding_logreg_unweighted", "phase3b_expanding", "logreg_unweighted"),
        ("p3b_expanding_xgboost_unweighted", "phase3b_expanding", "xgboost_unweighted"),
    ]

    naive_val = evaluate_naive_baseline(y_val)
    naive_val_cost = _cost_for_threshold(
        y_val, np.zeros(len(y_val)), 0.5, cost_fp=cost_fp, cost_fn=cost_fn
    )
    validation_table: dict[str, dict[str, Any]] = {
        "naive_always_on_time": {**naive_val, "cost": naive_val_cost, "feature_set": "none"},
    }
    fitted: dict[str, tuple[Pipeline, str, float]] = {}

    for exp_name, feat_key, model_kind in experiment_specs:
        x_all, cols = feature_sets[feat_key]
        pipe = _make_model_pipeline(model_kind, cols, scale_pos_weight, fast=fast)
        pipe.fit(x_all.iloc[is_train], y_train)
        val_prob = pipe.predict_proba(x_all.iloc[is_val])[:, 1]

        opt_thr, _ = find_cost_optimal_threshold(y_val, val_prob, cost_fp=cost_fp, cost_fn=cost_fn)
        metrics = compute_metrics(y_val, val_prob, threshold=opt_thr)
        cost_info = _cost_for_threshold(y_val, val_prob, opt_thr, cost_fp=cost_fp, cost_fn=cost_fn)
        validation_table[exp_name] = {
            **metrics,
            "cost": cost_info,
            "feature_set": feat_key,
            "model_kind": model_kind,
        }
        fitted[exp_name] = (pipe, feat_key, opt_thr)
        logger.info(
            "EXP=%s val_pr_auc=%.4f val_roc_auc=%.4f thr=%.4f val_cost=%.1f (per_order=%.4f)",
            exp_name,
            metrics["pr_auc"],
            metrics["roc_auc"],
            opt_thr,
            cost_info["total_cost"],
            cost_info["cost_per_order"],
        )

    # Select winner strictly on validation PR-AUC (tie-break by lower validation cost).
    best_name = max(
        fitted.keys(),
        key=lambda name: (
            validation_table[name]["pr_auc"],
            -validation_table[name]["cost"]["total_cost"],
            name,
        ),
    )
    best_pipe, best_feat_key, best_thr = fitted[best_name]
    best_x_all, best_cols = feature_sets[best_feat_key]

    # Touch the holdout TEST set ONCE for final reporting.
    test_prob = best_pipe.predict_proba(best_x_all.iloc[is_test])[:, 1]
    test_metrics = compute_metrics(y_test, test_prob, threshold=best_thr)
    test_cost = _cost_for_threshold(y_test, test_prob, best_thr, cost_fp=cost_fp, cost_fn=cost_fn)
    test_naive = evaluate_naive_baseline(y_test)
    test_naive_cost = _cost_for_threshold(
        y_test, np.zeros(len(y_test)), 0.5, cost_fp=cost_fp, cost_fn=cost_fn
    )

    evaluation: dict[str, Any] = {
        "experiment_version": EXPERIMENT_VERSION,
        "random_state": RANDOM_STATE,
        "cost_ratio": {
            "cost_fp": cost_fp,
            "cost_fn": cost_fn,
            "bayes_optimal_threshold": round(cost_fp / (cost_fp + cost_fn), 6),
        },
        "selection_metric": "validation_pr_auc",
        "selected_experiment": best_name,
        "selected_feature_set": best_feat_key,
        "selected_threshold": best_thr,
        "splits": {
            "train": _describe_split(train_df),
            "validation": _describe_split(val_df),
            "test": _describe_split(test_df),
        },
        "validation_experiments": validation_table,
        "test_final_selected": {**test_metrics, "cost": test_cost},
        "test_naive_baseline": {**test_naive, "cost": test_naive_cost},
        "feature_importance_top_20": extract_feature_importance(best_pipe, top_n=20),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_pipe, output_dir / "candidate_model.joblib")
    (output_dir / "evaluation.json").write_text(
        json.dumps(evaluation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    metadata: dict[str, Any] = {
        "experiment_version": EXPERIMENT_VERSION,
        "trained_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "selected_experiment": best_name,
        "selected_feature_set": best_feat_key,
        "selected_threshold": best_thr,
        "cost_fp": cost_fp,
        "cost_fn": cost_fn,
        "feature_columns": list(best_cols),
        "test_metrics": test_metrics,
    }
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return evaluation, metadata


def main() -> None:
    """CLI entrypoint for `python -m src.ml.phase3b_train`."""
    cfg: Settings = get_settings()
    raw_df = load_phase3b_raw_dataset(cfg)
    out_dir = REPO_ROOT / "models" / "experiments" / "phase3b"
    evaluation, _ = run_phase3b_experiments(raw_df, output_dir=out_dir, fast=False)
    print(f"Selected: {evaluation['selected_experiment']}")
    print(f"Threshold (val 1:5 cost-opt): {evaluation['selected_threshold']}")
    print(f"Test ROC-AUC: {evaluation['test_final_selected']['roc_auc']}")
    print(f"Test PR-AUC: {evaluation['test_final_selected']['pr_auc']}")
    print(f"Test F1: {evaluation['test_final_selected']['f1']}")
    print(f"Test cost: {evaluation['test_final_selected']['cost']}")


if __name__ == "__main__":
    main()
