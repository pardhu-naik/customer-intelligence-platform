"""Evaluation metrics, threshold tuning, calibration curves, and feature importance helpers."""

from typing import Any

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def find_best_f1_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
) -> tuple[float, float]:
    """Find the probability threshold maximizing F1 on the precision-recall curve."""
    precisions, recalls, thresholds = precision_recall_curve(y_true, y_prob)
    if len(thresholds) == 0:
        return 0.5, 0.0

    # precision_recall_curve returns one extra (1.0, 0.0) endpoint without a threshold.
    p = precisions[:-1]
    r = recalls[:-1]
    denom = p + r
    f1s = np.divide(
        2.0 * p * r,
        denom,
        out=np.zeros_like(denom, dtype=float),
        where=denom > 0,
    )
    best_idx = int(np.argmax(f1s))
    return _round(float(thresholds[best_idx])), _round(float(f1s[best_idx]))


def precision_at_recall(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    target_recall: float = 0.50,
) -> dict[str, float | None]:
    """Return the highest achievable precision where recall >= target_recall."""
    precisions, recalls, thresholds = precision_recall_curve(y_true, y_prob)
    if len(thresholds) == 0:
        return {
            "target_recall": target_recall,
            "achieved_recall": None,
            "precision": None,
            "threshold": None,
        }

    p = precisions[:-1]
    r = recalls[:-1]
    mask = r >= target_recall
    if not np.any(mask):
        return {
            "target_recall": target_recall,
            "achieved_recall": None,
            "precision": None,
            "threshold": None,
        }

    masked_indices = np.flatnonzero(mask)
    best_local = int(np.argmax(p[masked_indices]))
    best_idx = int(masked_indices[best_local])
    return {
        "target_recall": target_recall,
        "achieved_recall": _round(float(r[best_idx])),
        "precision": _round(float(p[best_idx])),
        "threshold": _round(float(thresholds[best_idx])),
    }


def compute_calibration_points(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    n_bins: int = 10,
) -> dict[str, list[float] | list[int]]:
    """Compute reliability diagram bins and sample counts for JSON serialization."""
    prob_true, prob_pred = calibration_curve(y_true, y_prob, n_bins=n_bins, strategy="uniform")
    # Match sklearn's uniform binning over [0, 1] with right-closed last bin.
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    bin_ids = np.searchsorted(bins[1:-1], y_prob)
    counts = np.bincount(bin_ids, minlength=n_bins)
    non_empty_counts = [int(c) for c in counts if c > 0]
    return {
        "mean_predicted_prob": [_round(v) for v in prob_pred],
        "fraction_of_positives": [_round(v) for v in prob_true],
        "bin_counts": non_empty_counts,
    }


def compute_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
    *,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Compute binary classification metrics, confusion matrix, and calibration data."""
    y_true_arr = np.asarray(y_true, dtype=int)
    y_prob_arr = np.asarray(y_prob, dtype=float)
    y_pred = (y_prob_arr >= threshold).astype(int)

    has_both_classes = len(np.unique(y_true_arr)) == 2
    roc_auc = roc_auc_score(y_true_arr, y_prob_arr) if has_both_classes else 0.5
    pr_auc = average_precision_score(y_true_arr, y_prob_arr) if has_both_classes else 0.0
    tn, fp, fn, tp = confusion_matrix(y_true_arr, y_pred, labels=[0, 1]).ravel()

    return {
        "threshold": _round(threshold),
        "n_samples": int(len(y_true_arr)),
        "positive_rate": _round(float(np.mean(y_true_arr))),
        "predicted_positive_rate": _round(float(np.mean(y_pred))),
        "accuracy": _round(accuracy_score(y_true_arr, y_pred)),
        "roc_auc": _round(roc_auc),
        "pr_auc": _round(pr_auc),
        "brier_score": _round(brier_score_loss(y_true_arr, y_prob_arr)),
        "precision": _round(precision_score(y_true_arr, y_pred, zero_division=0)),
        "recall": _round(recall_score(y_true_arr, y_pred, zero_division=0)),
        "f1": _round(f1_score(y_true_arr, y_pred, zero_division=0)),
        "precision_at_50_recall": precision_at_recall(y_true_arr, y_prob_arr, target_recall=0.50),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "calibration_curve": compute_calibration_points(y_true_arr, y_prob_arr, n_bins=n_bins),
    }


def evaluate_naive_baseline(y_true: np.ndarray) -> dict[str, Any]:
    """Evaluate a naive classifier that always predicts 'on time' (probability 0.0)."""
    y_true_arr = np.asarray(y_true, dtype=int)
    zeros = np.zeros(len(y_true_arr), dtype=float)
    metrics = compute_metrics(y_true_arr, zeros, threshold=0.5)
    # Average precision of a constant 0 score equals class prevalence in practice.
    metrics["pr_auc"] = _round(float(np.mean(y_true_arr)))
    return metrics


def extract_feature_importance(
    pipeline: Pipeline,
    top_n: int = 20,
) -> list[dict[str, float | str]]:
    """Extract top feature importances (XGBoost gain/weight or |coef_|) deterministically."""
    preprocessor = pipeline.named_steps["preprocessor"]
    model = pipeline.named_steps["model"]
    feature_names = list(preprocessor.get_feature_names_out())

    if hasattr(model, "feature_importances_"):
        raw_scores = np.asarray(model.feature_importances_, dtype=float)
    elif hasattr(model, "coef_"):
        raw_scores = np.abs(np.asarray(model.coef_, dtype=float).ravel())
    else:
        return []

    pairs = sorted(
        zip(feature_names, raw_scores, strict=True),
        key=lambda item: (-float(item[1]), str(item[0])),
    )
    return [
        {"feature": str(name), "importance": _round(float(score))} for name, score in pairs[:top_n]
    ]
