"""Reusable inference helper shared by the API service and batch checks."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from sklearn.pipeline import Pipeline

from src.ml.features import FEATURE_COLUMNS


@dataclass(frozen=True)
class ModelBundle:
    """Loaded scikit-learn pipeline plus metadata required for serving."""

    pipeline: Pipeline
    model_version: str
    threshold: float
    feature_columns: tuple[str, ...]


def load_model_bundle(model_path: Path, metadata_path: Path | None = None) -> ModelBundle:
    """Load serialized model pipeline and metadata JSON from disk."""
    meta_file = metadata_path or (model_path.parent / "metadata.json")
    pipeline: Pipeline = joblib.load(model_path)
    metadata = json.loads(meta_file.read_text(encoding="utf-8"))
    return ModelBundle(
        pipeline=pipeline,
        model_version=str(metadata["model_version"]),
        threshold=float(metadata["selected_threshold"]),
        feature_columns=tuple(metadata.get("feature_columns", FEATURE_COLUMNS)),
    )


def predict_single(bundle: ModelBundle, features: dict[str, Any]) -> dict[str, Any]:
    """Score one purchase-time feature dict and return prediction payload."""
    row = {col: features.get(col) for col in bundle.feature_columns}
    df = pd.DataFrame([row], columns=list(bundle.feature_columns))
    probability = float(bundle.pipeline.predict_proba(df)[0, 1])
    prediction = int(probability >= bundle.threshold)
    return {
        "prediction": prediction,
        "probability": round(probability, 6),
        "threshold": bundle.threshold,
        "model_version": bundle.model_version,
    }
