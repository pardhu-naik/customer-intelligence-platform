"""Model loading and startup feature-contract verification for the FastAPI service.

Trust assumption: model artifacts are loaded via joblib (pickle-based). Only load
artifacts produced by this repository's trusted training pipeline.
"""

import json
from pathlib import Path
from typing import Any

from src.common.logging import get_logger
from src.ml.predict import ModelBundle, load_model_bundle

logger = get_logger(__name__)


def load_evaluation_artifacts(
    model_path: Path,
    metadata_path: Path | None = None,
    evaluation_path: Path | None = None,
) -> dict[str, Any] | None:
    """Load saved evaluation.json and metadata.json, returning None if either is missing."""
    meta_file = metadata_path or (model_path.parent / "metadata.json")
    eval_file = evaluation_path or (model_path.parent / "evaluation.json")
    if not meta_file.is_file() or not eval_file.is_file():
        return None
    evaluation = json.loads(eval_file.read_text(encoding="utf-8"))
    metadata = json.loads(meta_file.read_text(encoding="utf-8"))
    return {"evaluation": evaluation, "metadata": metadata}


def validate_feature_contract(
    bundle: ModelBundle,
    expected_features: frozenset[str],
) -> None:
    """Fail startup if metadata.json feature_columns differs from the API schema."""
    model_features = frozenset(bundle.feature_columns)
    if model_features != expected_features:
        missing_in_api = sorted(model_features - expected_features)
        extra_in_api = sorted(expected_features - model_features)
        raise ValueError(
            "API input schema does not match model metadata feature_columns. "
            f"missing_in_api={missing_in_api} extra_in_api={extra_in_api}"
        )


def load_model_for_api(
    model_path: Path,
    expected_features: frozenset[str],
    metadata_path: Path | None = None,
) -> ModelBundle | None:
    """Load the model bundle if present, returning None when artifacts are missing.

    When both model and metadata files exist, feature-contract mismatches raise
    ValueError so the service fails fast rather than serving misaligned inputs.
    """
    meta_file = metadata_path or (model_path.parent / "metadata.json")
    if not model_path.is_file() or not meta_file.is_file():
        logger.warning(
            "Model artifacts unavailable (model_exists=%s metadata_exists=%s); starting degraded.",
            model_path.is_file(),
            meta_file.is_file(),
        )
        return None

    bundle = load_model_bundle(model_path, metadata_path=meta_file)
    validate_feature_contract(bundle, expected_features)
    logger.info(
        "Loaded model version=%s threshold=%.6f features=%d",
        bundle.model_version,
        bundle.threshold,
        len(bundle.feature_columns),
    )
    return bundle
