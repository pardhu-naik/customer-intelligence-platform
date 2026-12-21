"""Pydantic v2 request, response, health, and stats schemas for the prediction API."""

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VALID_BR_STATES: frozenset[str] = frozenset(
    {
        "AC",
        "AL",
        "AM",
        "AP",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MG",
        "MS",
        "MT",
        "PA",
        "PB",
        "PE",
        "PI",
        "PR",
        "RJ",
        "RN",
        "RO",
        "RR",
        "RS",
        "SC",
        "SE",
        "SP",
        "TO",
    }
)

PaymentType = Literal["credit_card", "boleto", "voucher", "debit_card", "unknown"]

CATEGORY_PATTERN = r"^[a-z0-9_]+$"
SERVER_DERIVED_FEATURES: frozenset[str] = frozenset({"freight_ratio", "same_state"})


class PredictionRequest(BaseModel):
    """Validated purchase-time inputs accepted by POST /predict.

    Unknown fields (including post-purchase leakage columns) are rejected with HTTP 422.
    Derived features (`freight_ratio` and `same_state`) are computed server-side so
    callers cannot submit contradictory values.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    total_price: float = Field(ge=0.0, allow_inf_nan=False)
    total_freight: float = Field(ge=0.0, allow_inf_nan=False)
    num_items: int = Field(ge=1)
    num_distinct_products: int = Field(ge=1)
    num_sellers: int = Field(ge=1)

    total_weight_g: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    max_weight_g: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    total_volume_cm3: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    avg_photos_qty: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)

    primary_category: str = Field(
        default="unknown",
        min_length=1,
        max_length=100,
        pattern=CATEGORY_PATTERN,
    )
    customer_state: str
    seller_state: str
    seller_customer_distance_km: float | None = Field(
        default=None,
        ge=0.0,
        le=20040.0,
        allow_inf_nan=False,
    )

    purchase_month: int = Field(ge=1, le=12)
    purchase_dayofweek: int = Field(ge=0, le=6)
    purchase_hour: int = Field(ge=0, le=23)
    estimated_delivery_days: float = Field(gt=0.0, le=365.0, allow_inf_nan=False)

    primary_payment_type: PaymentType = "unknown"
    max_installments: int | None = Field(default=None, ge=0, le=48)
    total_payment_value: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)

    @field_validator("customer_state", "seller_state")
    @classmethod
    def validate_br_state(cls, value: str) -> str:
        """Normalize Brazilian state code to uppercase and enforce valid UF membership."""
        code = value.upper()
        if code not in VALID_BR_STATES:
            raise ValueError(f"Invalid Brazilian state code: '{value}'")
        return code

    @model_validator(mode="after")
    def validate_cross_field_consistency(self) -> "PredictionRequest":
        """Check logical consistency across related count and weight fields."""
        if self.num_distinct_products > self.num_items:
            raise ValueError("num_distinct_products cannot exceed num_items")
        if self.num_sellers > self.num_items:
            raise ValueError("num_sellers cannot exceed num_items")
        if (
            self.max_weight_g is not None
            and self.total_weight_g is not None
            and self.max_weight_g > self.total_weight_g
        ):
            raise ValueError("max_weight_g cannot exceed total_weight_g")
        return self

    def to_feature_dict(self) -> dict[str, Any]:
        """Convert validated raw inputs into the full model feature dictionary."""
        data = self.model_dump()
        data["freight_ratio"] = (
            self.total_freight / self.total_price if self.total_price > 0.0 else math.nan
        )
        data["same_state"] = 1.0 if self.customer_state == self.seller_state else 0.0
        return data


EXPECTED_API_FEATURES: frozenset[str] = (
    frozenset(PredictionRequest.model_fields.keys()) | SERVER_DERIVED_FEATURES
)


class PredictionResponse(BaseModel):
    """Response payload returned by POST /predict."""

    prediction: Literal[0, 1]
    probability: float = Field(ge=0.0, le=1.0)
    threshold: float
    model_version: str


class LiveResponse(BaseModel):
    """Response payload returned by GET /live."""

    status: Literal["alive"]


class HealthResponse(BaseModel):
    """Response payload returned by GET /health."""

    status: Literal["ok", "degraded"]
    model_loaded: bool
    model_version: str | None


class LatencySummary(BaseModel):
    """Observed request latency percentiles in milliseconds."""

    p50: float | None
    p95: float | None


class StatsResponse(BaseModel):
    """In-memory runtime statistics since process startup."""

    uptime_seconds: float
    total_requests: int
    predict_requests: int
    analytics_requests: int
    client_error_count: int
    validation_error_count: int
    server_error_count: int
    latency_ms: LatencySummary


class AnalyticsQueryInfo(BaseModel):
    """Summary entry for an available allowlisted analytics endpoint."""

    slug: str
    path: str
    filename: str
    description: str
    denominator_note: str | None = None


class AnalyticsListResponse(BaseModel):
    """Response payload returned by GET /analytics."""

    queries: list[AnalyticsQueryInfo]


class AnalyticsQueryResponse(BaseModel):
    """Response payload returned by GET /analytics/{slug}."""

    slug: str
    query_file: str
    denominator_note: str | None = None
    columns: list[str]
    row_count: int
    rows: list[dict[str, Any]]
