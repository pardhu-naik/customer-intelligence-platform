"""Tests for the Phase 4 FastAPI prediction service."""

import json
from pathlib import Path

import joblib
import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError
from sklearn.dummy import DummyClassifier
from sklearn.pipeline import Pipeline

from src.api.analytics import ANALYTICS_QUERIES, SQL_ANALYSIS_DIR
from src.api.main import create_app
from src.api.schemas import EXPECTED_API_FEATURES
from src.common.config import get_settings
from src.ml.features import FEATURE_COLUMNS


def _valid_payload(**overrides) -> dict:
    payload = {
        "total_price": 120.0,
        "total_freight": 20.0,
        "num_items": 2,
        "num_distinct_products": 2,
        "num_sellers": 1,
        "total_weight_g": 800.0,
        "max_weight_g": 500.0,
        "total_volume_cm3": 4000.0,
        "avg_photos_qty": 2.0,
        "primary_category": "health_beauty",
        "customer_state": "sp",
        "seller_state": "RJ",
        "seller_customer_distance_km": 360.0,
        "purchase_month": 5,
        "purchase_dayofweek": 2,
        "purchase_hour": 14,
        "estimated_delivery_days": 12.0,
        "primary_payment_type": "credit_card",
        "max_installments": 3,
        "total_payment_value": 140.0,
    }
    payload.update(overrides)
    return payload


def _write_fake_model(
    model_dir: Path,
    *,
    feature_columns: list[str] | None = None,
    version: str = "test-v1",
    threshold: float = 0.2,
) -> tuple[Path, Path]:
    model_dir.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline([("clf", DummyClassifier(strategy="constant", constant=1))])
    pipe.fit([[0.0], [1.0]], [0, 1])

    model_path = model_dir / "late_delivery_model.joblib"
    meta_path = model_dir / "metadata.json"
    joblib.dump(pipe, model_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": version,
                "selected_threshold": threshold,
                "feature_columns": list(feature_columns or FEATURE_COLUMNS),
            }
        ),
        encoding="utf-8",
    )
    return model_path, meta_path


def test_api_schema_matches_ml_feature_columns() -> None:
    assert frozenset(FEATURE_COLUMNS) == EXPECTED_API_FEATURES


def test_live_and_health_and_predict_success(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path)

    with TestClient(app) as client:
        live_resp = client.get("/live")
        assert live_resp.status_code == 200
        assert live_resp.json() == {"status": "alive"}

        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {
            "status": "ok",
            "model_loaded": True,
            "model_version": "test-v1",
        }

        pred_resp = client.post("/predict", json=_valid_payload())
        assert pred_resp.status_code == 200
        body = pred_resp.json()
        assert body["prediction"] in (0, 1)
        assert 0.0 <= body["probability"] <= 1.0
        assert body["threshold"] == 0.2
        assert body["model_version"] == "test-v1"

        stats_resp = client.get("/stats")
        assert stats_resp.status_code == 200
        stats = stats_resp.json()
        assert stats["total_requests"] == 3
        assert stats["predict_requests"] == 1
        assert stats["analytics_requests"] == 0
        assert stats["client_error_count"] == 0
        assert stats["validation_error_count"] == 0
        assert stats["server_error_count"] == 0
        assert stats["latency_ms"]["p50"] is not None
        assert stats["latency_ms"]["p95"] is not None


def test_missing_model_live_200_health_503_predict_503(tmp_path: Path) -> None:
    app = create_app(
        model_path=tmp_path / "does_not_exist.joblib",
        metadata_path=tmp_path / "does_not_exist.json",
    )
    with TestClient(app) as client:
        assert client.get("/live").status_code == 200

        health_resp = client.get("/health")
        assert health_resp.status_code == 503
        assert health_resp.json() == {
            "status": "degraded",
            "model_loaded": False,
            "model_version": None,
        }

        pred_resp = client.post("/predict", json=_valid_payload())
        assert pred_resp.status_code == 503
        assert pred_resp.json() == {"detail": "Model is not loaded"}

        stats = client.get("/stats").json()
        assert stats["client_error_count"] == 0
        assert stats["validation_error_count"] == 0
        assert stats["server_error_count"] == 2


def test_startup_fails_on_metadata_feature_mismatch(tmp_path: Path) -> None:
    bad_features = [col for col in FEATURE_COLUMNS if col != "total_freight"] + ["mystery_feature"]
    model_path, meta_path = _write_fake_model(tmp_path, feature_columns=bad_features)
    app = create_app(model_path=model_path, metadata_path=meta_path)

    with (
        pytest.raises(ValueError, match="does not match model metadata feature_columns"),
        TestClient(app),
    ):
        pass


@pytest.mark.parametrize(
    "bad_payload",
    [
        _valid_payload(total_price=-1.0),
        _valid_payload(estimated_delivery_days=0.0),
        _valid_payload(customer_state="XX"),
        _valid_payload(seller_state="SPX"),
        _valid_payload(primary_category="Health Beauty!"),
        _valid_payload(primary_category="UPPERCASE"),
        _valid_payload(primary_category="a" * 101),
        _valid_payload(primary_category=""),
        _valid_payload(primary_payment_type="crypto"),
        _valid_payload(purchase_month=13),
        _valid_payload(purchase_dayofweek=7),
        _valid_payload(purchase_hour=24),
        _valid_payload(num_distinct_products=5, num_items=2),
        _valid_payload(num_sellers=3, num_items=2),
        _valid_payload(max_weight_g=1000.0, total_weight_g=500.0),
        _valid_payload(review_score=5),
        _valid_payload(order_delivered_customer_date="2018-05-01 00:00:00"),
    ],
)
def test_predict_rejects_invalid_inputs_with_422(tmp_path: Path, bad_payload: dict) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path)
    with TestClient(app) as client:
        resp = client.post("/predict", json=bad_payload)
        assert resp.status_code == 422


def test_predict_rejects_missing_required_field_with_422(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path)
    payload = _valid_payload()
    del payload["estimated_delivery_days"]

    with TestClient(app) as client:
        resp = client.post("/predict", json=payload)
        assert resp.status_code == 422


def test_unhandled_error_returns_500_without_stack_trace(tmp_path: Path, monkeypatch) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path)

    def boom(_bundle, _features):
        raise RuntimeError("secret internal failure details")

    monkeypatch.setattr("src.api.main.predict_single", boom)

    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post("/predict", json=_valid_payload())
        assert resp.status_code == 500
        assert resp.json() == {"detail": "Internal server error"}
        assert "Traceback" not in resp.text
        assert "secret internal failure" not in resp.text


def test_stats_separates_422_client_errors_from_5xx_server_errors(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(
        model_path=model_path,
        metadata_path=meta_path,
        query_runner=lambda _spec: (_ for _ in ()).throw(OperationalError("db secret")),
    )
    with TestClient(app) as client:
        assert client.post("/predict", json=_valid_payload(total_price=-5.0)).status_code == 422
        assert client.get("/analytics/unknown-slug").status_code == 404
        assert client.get("/analytics/repeat-purchase-rate").status_code == 503

        stats = client.get("/stats").json()
        assert stats["total_requests"] == 3
        assert stats["predict_requests"] == 1
        assert stats["analytics_requests"] == 2
        assert stats["client_error_count"] == 2
        assert stats["validation_error_count"] == 1
        assert stats["server_error_count"] == 1


def test_analytics_allowlist_maps_to_real_sql_files(tmp_path: Path) -> None:
    assert len(ANALYTICS_QUERIES) == 10
    for spec in ANALYTICS_QUERIES:
        assert (SQL_ANALYSIS_DIR / spec.filename).is_file()

    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(
        model_path=model_path,
        metadata_path=meta_path,
        query_runner=lambda spec: (["metric"], [{"metric": spec.slug}]),
    )
    with TestClient(app) as client:
        list_resp = client.get("/analytics")
        assert list_resp.status_code == 200
        queries = list_resp.json()["queries"]
        assert len(queries) == 10

        run_resp = client.get("/analytics/repeat-purchase-rate")
        assert run_resp.status_code == 200
        assert run_resp.json() == {
            "slug": "repeat-purchase-rate",
            "query_file": "07_repeat_purchase_rate.sql",
            "denominator_note": None,
            "columns": ["metric"],
            "row_count": 1,
            "rows": [{"metric": "repeat-purchase-rate"}],
        }


def test_analytics_db_error_returns_503_without_details(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(
        model_path=model_path,
        metadata_path=meta_path,
        query_runner=lambda _spec: (_ for _ in ()).throw(OperationalError("password=leak")),
    )
    with TestClient(app) as client:
        resp = client.get("/analytics/top-categories")
        assert resp.status_code == 503
        assert resp.json() == {"detail": "Database is unavailable"}
        assert "password=leak" not in resp.text


def test_cors_allows_configured_react_origin_and_blocks_others(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path)
    with TestClient(app) as client:
        allowed = client.options(
            "/predict",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

        blocked = client.options(
            "/predict",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert blocked.headers.get("access-control-allow-origin") is None


def test_model_evaluation_returns_200_when_present_and_503_when_missing(tmp_path: Path) -> None:
    model_path, meta_path = _write_fake_model(tmp_path)
    eval_path = tmp_path / "evaluation.json"
    eval_payload = {
        "model_version": "test-v1",
        "selected_model": "logreg_unweighted",
        "selected_threshold": 0.2,
    }
    eval_path.write_text(json.dumps(eval_payload), encoding="utf-8")

    app_ok = create_app(
        model_path=model_path,
        metadata_path=meta_path,
        evaluation_path=eval_path,
    )
    with TestClient(app_ok) as client:
        resp = client.get("/model/evaluation")
        assert resp.status_code == 200
        body = resp.json()
        assert body["evaluation"] == eval_payload
        assert body["metadata"]["model_version"] == "test-v1"

    app_missing = create_app(
        model_path=tmp_path / "missing.joblib",
        metadata_path=tmp_path / "missing_meta.json",
        evaluation_path=tmp_path / "missing_eval.json",
    )
    with TestClient(app_missing) as client:
        resp = client.get("/model/evaluation")
        assert resp.status_code == 503
        assert resp.json() == {"detail": "Model evaluation artifacts are unavailable"}


def test_live_analytics_endpoint_against_postgres(tmp_path: Path) -> None:
    cfg = get_settings()
    try:
        import psycopg

        with psycopg.connect(f"{cfg.dsn} connect_timeout=2"):
            pass
    except Exception:
        pytest.skip("PostgreSQL is not reachable in this environment")

    model_path, meta_path = _write_fake_model(tmp_path)
    app = create_app(model_path=model_path, metadata_path=meta_path, settings=cfg)
    with TestClient(app) as client:
        rev_resp = client.get("/analytics/late-delivery-review-score")
        assert rev_resp.status_code == 200
        body = rev_resp.json()
        assert body["slug"] == "late-delivery-review-score"
        assert body["row_count"] == 2
        assert "reviewed delivered orders" in (body["denominator_note"] or "")
        assert "avg_review_score" in body["columns"]

        rep_resp = client.get("/analytics/repeat-purchase-rate")
        assert rep_resp.status_code == 200
        rep_row = rep_resp.json()["rows"][0]
        assert type(rep_row["total_orders"]) is int
        assert type(rep_row["orders_from_repeat_customers"]) is int
        assert type(rep_row["repeat_customers"]) is int

        monthly_resp = client.get("/analytics/late-delivery-monthly")
        assert monthly_resp.status_code == 200
        assert "all delivered orders" in (monthly_resp.json()["denominator_note"] or "")
