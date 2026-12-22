"""FastAPI service exposing late-delivery predictions, analytics, health, and stats."""

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.analytics import (
    ANALYTICS_QUERIES,
    ANALYTICS_QUERY_MAP,
    SQL_ANALYSIS_DIR,
    AnalyticsQuerySpec,
    execute_analytics_query,
)
from src.api.model_loader import load_evaluation_artifacts, load_model_for_api
from src.api.schemas import (
    EXPECTED_API_FEATURES,
    AnalyticsListResponse,
    AnalyticsQueryInfo,
    AnalyticsQueryResponse,
    HealthResponse,
    LatencySummary,
    LiveResponse,
    PredictionRequest,
    PredictionResponse,
    StatsResponse,
)
from src.common.config import Settings, get_settings
from src.common.logging import get_logger
from src.ml.predict import ModelBundle, predict_single

logger = get_logger(__name__)

MAX_LATENCY_SAMPLES = 10_000

QueryRunner = Callable[[AnalyticsQuerySpec], tuple[list[str], list[dict[str, Any]]]]


class RequestStats:
    """Thread-safe in-memory request counter and bounded latency recorder."""

    def __init__(self, max_samples: int = MAX_LATENCY_SAMPLES) -> None:
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._total_requests = 0
        self._predict_requests = 0
        self._analytics_requests = 0
        self._client_error_count = 0
        self._validation_error_count = 0
        self._server_error_count = 0
        self._latencies_ms: deque[float] = deque(maxlen=max_samples)

    def record(self, path: str, status_code: int, duration_ms: float) -> None:
        """Record one completed HTTP request, separating 4xx client and 5xx server errors."""
        with self._lock:
            self._total_requests += 1
            if path == "/predict":
                self._predict_requests += 1
            elif path == "/analytics" or path.startswith("/analytics/"):
                self._analytics_requests += 1
            if 400 <= status_code < 500:
                self._client_error_count += 1
                if status_code == 422:
                    self._validation_error_count += 1
            elif status_code >= 500:
                self._server_error_count += 1
            self._latencies_ms.append(duration_ms)

    @staticmethod
    def _percentile(sorted_values: list[float], pct: float) -> float | None:
        if not sorted_values:
            return None
        rank = max(0, math.ceil(pct / 100.0 * len(sorted_values)) - 1)
        return round(sorted_values[rank], 3)

    def snapshot(self) -> StatsResponse:
        """Return a thread-safe snapshot of accumulated runtime stats."""
        with self._lock:
            samples = sorted(self._latencies_ms)
            return StatsResponse(
                uptime_seconds=round(time.monotonic() - self._started_at, 2),
                total_requests=self._total_requests,
                predict_requests=self._predict_requests,
                analytics_requests=self._analytics_requests,
                client_error_count=self._client_error_count,
                validation_error_count=self._validation_error_count,
                server_error_count=self._server_error_count,
                latency_ms=LatencySummary(
                    p50=self._percentile(samples, 50.0),
                    p95=self._percentile(samples, 95.0),
                ),
            )


def create_app(
    model_path: Path | None = None,
    metadata_path: Path | None = None,
    evaluation_path: Path | None = None,
    *,
    settings: Settings | None = None,
    sql_dir: Path = SQL_ANALYSIS_DIR,
    query_runner: QueryRunner | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    resolved_model_path = model_path or cfg.model_path

    def _default_runner(spec: AnalyticsQuerySpec) -> tuple[list[str], list[dict[str, Any]]]:
        return execute_analytics_query(spec, sql_dir=sql_dir, settings=cfg)

    runner: QueryRunner = query_runner or _default_runner

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.stats = RequestStats()
        bundle: ModelBundle | None = load_model_for_api(
            model_path=resolved_model_path,
            expected_features=EXPECTED_API_FEATURES,
            metadata_path=metadata_path,
        )
        application.state.model_bundle = bundle
        yield

    application = FastAPI(
        title="Customer Intelligence Platform API",
        version="1.0.0",
        description="Late-delivery prediction and SQL analytics API for the React frontend.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @application.middleware("http")
    async def log_and_track_requests(request: Request, call_next):
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            stats: RequestStats | None = getattr(application.state, "stats", None)
            if stats is not None:
                stats.record(request.url.path, status_code, duration_ms)
            # Log metadata only — never log request bodies or sensitive payloads.
            logger.info(
                "method=%s path=%s status=%d duration_ms=%.3f",
                request.method,
                request.url.path,
                status_code,
                duration_ms,
            )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while serving %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @application.get("/live", response_model=LiveResponse)
    def live() -> LiveResponse:
        """Liveness probe returning 200 whenever the process is running."""
        return LiveResponse(status="alive")

    @application.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
    )
    def health(request: Request) -> JSONResponse | HealthResponse:
        """Readiness probe returning 200 when model is loaded, 503 when degraded."""
        bundle: ModelBundle | None = request.app.state.model_bundle
        if bundle is None:
            payload = HealthResponse(status="degraded", model_loaded=False, model_version=None)
            return JSONResponse(status_code=503, content=payload.model_dump())
        return HealthResponse(
            status="ok",
            model_loaded=True,
            model_version=bundle.model_version,
        )

    @application.get("/stats", response_model=StatsResponse)
    def stats(request: Request) -> StatsResponse:
        """Return request counts, separated error counts, and latency percentiles."""
        tracker: RequestStats = request.app.state.stats
        return tracker.snapshot()

    @application.get("/analytics", response_model=AnalyticsListResponse)
    def list_analytics() -> AnalyticsListResponse:
        """List all allowlisted Phase 2 SQL analytics endpoints."""
        return AnalyticsListResponse(
            queries=[
                AnalyticsQueryInfo(
                    slug=spec.slug,
                    path=f"/analytics/{spec.slug}",
                    filename=spec.filename,
                    description=spec.description,
                    denominator_note=spec.denominator_note,
                )
                for spec in ANALYTICS_QUERIES
            ]
        )

    @application.get(
        "/analytics/{slug}",
        response_model=AnalyticsQueryResponse,
        responses={
            404: {"description": "Unknown analytics query"},
            503: {"description": "DB down"},
        },
    )
    def run_analytics(slug: str) -> AnalyticsQueryResponse:
        """Execute one allowlisted Phase 2 SQL analysis query against PostgreSQL."""
        spec = ANALYTICS_QUERY_MAP.get(slug)
        if spec is None:
            raise HTTPException(status_code=404, detail="Unknown analytics query")
        try:
            columns, rows = runner(spec)
        except psycopg.Error as exc:
            logger.exception("Database error executing analytics query slug=%s", slug)
            raise HTTPException(status_code=503, detail="Database is unavailable") from exc
        return AnalyticsQueryResponse(
            slug=spec.slug,
            query_file=spec.filename,
            denominator_note=spec.denominator_note,
            columns=columns,
            row_count=len(rows),
            rows=rows,
        )

    @application.get(
        "/model/evaluation",
        responses={503: {"description": "Model evaluation artifacts unavailable"}},
    )
    def model_evaluation() -> JSONResponse:
        """Return saved Phase 3 evaluation.json and metadata.json artifacts."""
        artifacts = load_evaluation_artifacts(
            model_path=resolved_model_path,
            metadata_path=metadata_path,
            evaluation_path=evaluation_path,
        )
        if artifacts is None:
            return JSONResponse(
                status_code=503,
                content={"detail": "Model evaluation artifacts are unavailable"},
            )
        return JSONResponse(status_code=200, content=artifacts)

    @application.post("/predict", response_model=PredictionResponse)
    def predict(payload: PredictionRequest, request: Request) -> PredictionResponse:
        """Score a single purchase-time order payload for late-delivery risk."""
        bundle: ModelBundle | None = request.app.state.model_bundle
        if bundle is None:
            raise HTTPException(status_code=503, detail="Model is not loaded")

        features: dict[str, Any] = payload.to_feature_dict()
        result = predict_single(bundle, features)
        return PredictionResponse(**result)

    return application


app = create_app()
