"""Row-level parsing and validation rules for the raw Olist CSV datasets.

Implements Option A for order timestamp ordering (see docs/decisions.md):
- Hard reject: order_delivered_customer_date < order_purchase_timestamp.
- Warning (kept, not rejected): order_delivered_carrier_date < order_purchase_timestamp
  and order_delivered_customer_date < order_delivered_carrier_date, so valid downstream
  items, payments, and reviews are not cascade-dropped.
"""

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

TIMESTAMP_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d")


@dataclass(frozen=True)
class RejectRecord:
    """A single row rejected by data quality validation."""

    table: str
    row_index: int
    reason: str
    raw_row: dict[str, str]


@dataclass(frozen=True)
class WarningRecord:
    """A non-blocking data quality anomaly logged without dropping the row."""

    table: str
    row_index: int
    reason: str
    raw_row: dict[str, str]


@dataclass
class ValidationResult:
    """Validated tuples ready for PostgreSQL COPY plus reject and warning logs."""

    valid_rows: list[tuple[Any, ...]] = field(default_factory=list)
    rejects: list[RejectRecord] = field(default_factory=list)
    warnings: list[WarningRecord] = field(default_factory=list)


def _clean_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped != "" else None


def _parse_required_str(row: dict[str, str], col: str) -> str:
    cleaned = _clean_str(row.get(col))
    if cleaned is None:
        raise ValueError(f"null_or_empty:{col}")
    return cleaned


def _parse_optional_str(row: dict[str, str], col: str) -> str | None:
    return _clean_str(row.get(col))


def _parse_state(row: dict[str, str], col: str) -> str:
    state = _parse_required_str(row, col).upper()
    if len(state) != 2 or not state.isalpha():
        raise ValueError(f"invalid_state:{col}")
    return state


def _parse_required_int(row: dict[str, str], col: str, min_value: int | None = None) -> int:
    raw = _parse_required_str(row, col)
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError(f"invalid_int:{col}") from exc
    if min_value is not None and parsed < min_value:
        raise ValueError(f"negative_or_below_min:{col}")
    return parsed


def _parse_optional_int(row: dict[str, str], col: str, min_value: int | None = None) -> int | None:
    raw = _clean_str(row.get(col))
    if raw is None:
        return None
    try:
        parsed = int(raw)
    except ValueError:
        # Some numeric columns in CSV exports may appear like '40.0'.
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"invalid_int:{col}") from exc
        if dec != dec.to_integral_value():
            raise ValueError(f"invalid_int:{col}") from None
        parsed = int(dec)
    if min_value is not None and parsed < min_value:
        raise ValueError(f"negative_or_below_min:{col}")
    return parsed


def _parse_required_decimal(
    row: dict[str, str], col: str, min_value: Decimal | None = None
) -> Decimal:
    raw = _parse_required_str(row, col)
    try:
        parsed = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"invalid_decimal:{col}") from exc
    if not parsed.is_finite():
        raise ValueError(f"non_finite_decimal:{col}")
    if min_value is not None and parsed < min_value:
        raise ValueError(f"negative_value:{col}")
    return parsed


def _parse_required_float(
    row: dict[str, str], col: str, min_value: float, max_value: float
) -> float:
    raw = _parse_required_str(row, col)
    try:
        parsed = float(raw)
    except ValueError as exc:
        raise ValueError(f"invalid_float:{col}") from exc
    if parsed < min_value or parsed > max_value:
        raise ValueError(f"out_of_range:{col}")
    return parsed


def _parse_timestamp_value(raw: str, col: str) -> datetime:
    for fmt in TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    raise ValueError(f"invalid_timestamp:{col}")


def _parse_required_timestamp(row: dict[str, str], col: str) -> datetime:
    raw = _parse_required_str(row, col)
    return _parse_timestamp_value(raw, col)


def _parse_optional_timestamp(row: dict[str, str], col: str) -> datetime | None:
    raw = _clean_str(row.get(col))
    if raw is None:
        return None
    return _parse_timestamp_value(raw, col)


def validate_category_translations(rows: Iterable[dict[str, str]]) -> ValidationResult:
    """Validate product_category_name_translation rows."""
    table = "product_category_translation"
    result = ValidationResult()
    seen_keys: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            category = _parse_required_str(row, "product_category_name")
            english = _parse_required_str(row, "product_category_name_english")
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue
        if category in seen_keys:
            result.rejects.append(
                RejectRecord(table, idx, "duplicate_pk:product_category_name", row)
            )
            continue
        seen_keys.add(category)
        result.valid_rows.append((category, english))
    return result


def validate_customers(rows: Iterable[dict[str, str]]) -> ValidationResult:
    """Validate customers rows."""
    table = "customers"
    result = ValidationResult()
    seen_keys: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            customer_id = _parse_required_str(row, "customer_id")
            unique_id = _parse_required_str(row, "customer_unique_id")
            zip_prefix = _parse_required_str(row, "customer_zip_code_prefix")
            city = _parse_required_str(row, "customer_city")
            state = _parse_state(row, "customer_state")
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue
        if customer_id in seen_keys:
            result.rejects.append(RejectRecord(table, idx, "duplicate_pk:customer_id", row))
            continue
        seen_keys.add(customer_id)
        result.valid_rows.append((customer_id, unique_id, zip_prefix, city, state))
    return result


def validate_sellers(rows: Iterable[dict[str, str]]) -> ValidationResult:
    """Validate sellers rows."""
    table = "sellers"
    result = ValidationResult()
    seen_keys: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            seller_id = _parse_required_str(row, "seller_id")
            zip_prefix = _parse_required_str(row, "seller_zip_code_prefix")
            city = _parse_required_str(row, "seller_city")
            state = _parse_state(row, "seller_state")
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue
        if seller_id in seen_keys:
            result.rejects.append(RejectRecord(table, idx, "duplicate_pk:seller_id", row))
            continue
        seen_keys.add(seller_id)
        result.valid_rows.append((seller_id, zip_prefix, city, state))
    return result


def validate_products(rows: Iterable[dict[str, str]]) -> ValidationResult:
    """Validate products rows and normalize source typo column names."""
    table = "products"
    result = ValidationResult()
    seen_keys: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            product_id = _parse_required_str(row, "product_id")
            category_name = _parse_optional_str(row, "product_category_name")
            name_length = _parse_optional_int(row, "product_name_lenght", min_value=0)
            description_length = _parse_optional_int(row, "product_description_lenght", min_value=0)
            photos_qty = _parse_optional_int(row, "product_photos_qty", min_value=0)
            weight_g = _parse_optional_int(row, "product_weight_g", min_value=0)
            length_cm = _parse_optional_int(row, "product_length_cm", min_value=0)
            height_cm = _parse_optional_int(row, "product_height_cm", min_value=0)
            width_cm = _parse_optional_int(row, "product_width_cm", min_value=0)
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue
        if product_id in seen_keys:
            result.rejects.append(RejectRecord(table, idx, "duplicate_pk:product_id", row))
            continue
        seen_keys.add(product_id)
        result.valid_rows.append(
            (
                product_id,
                category_name,
                name_length,
                description_length,
                photos_qty,
                weight_g,
                length_cm,
                height_cm,
                width_cm,
            )
        )
    return result


def validate_orders(
    rows: Iterable[dict[str, str]],
    valid_customer_ids: set[str],
) -> ValidationResult:
    """Validate orders rows with Option A handling for carrier/delivery timestamps."""
    table = "orders"
    result = ValidationResult()
    seen_keys: set[str] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            order_id = _parse_required_str(row, "order_id")
            customer_id = _parse_required_str(row, "customer_id")
            order_status = _parse_required_str(row, "order_status")
            purchase_ts = _parse_required_timestamp(row, "order_purchase_timestamp")
            approved_at = _parse_optional_timestamp(row, "order_approved_at")
            delivered_carrier = _parse_optional_timestamp(row, "order_delivered_carrier_date")
            delivered_customer = _parse_optional_timestamp(row, "order_delivered_customer_date")
            estimated_delivery = _parse_required_timestamp(row, "order_estimated_delivery_date")
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue

        if order_id in seen_keys:
            result.rejects.append(RejectRecord(table, idx, "duplicate_pk:order_id", row))
            continue
        if customer_id not in valid_customer_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:customer_id", row))
            continue
        if delivered_customer is not None and delivered_customer < purchase_ts:
            result.rejects.append(
                RejectRecord(table, idx, "impossible_date:delivered_before_purchase", row)
            )
            continue

        if delivered_carrier is not None and delivered_carrier < purchase_ts:
            result.warnings.append(
                WarningRecord(table, idx, "anomaly_date:carrier_before_purchase", row)
            )
        if (
            delivered_customer is not None
            and delivered_carrier is not None
            and delivered_customer < delivered_carrier
        ):
            result.warnings.append(
                WarningRecord(table, idx, "anomaly_date:delivered_before_carrier", row)
            )

        seen_keys.add(order_id)
        result.valid_rows.append(
            (
                order_id,
                customer_id,
                order_status,
                purchase_ts,
                approved_at,
                delivered_carrier,
                delivered_customer,
                estimated_delivery,
            )
        )
    return result


def validate_order_items(
    rows: Iterable[dict[str, str]],
    valid_order_ids: set[str],
    valid_product_ids: set[str],
    valid_seller_ids: set[str],
) -> ValidationResult:
    """Validate order_items rows including FK integrity and non-negative amounts."""
    table = "order_items"
    result = ValidationResult()
    seen_keys: set[tuple[str, int]] = set()
    zero = Decimal("0")
    for idx, row in enumerate(rows, start=1):
        try:
            order_id = _parse_required_str(row, "order_id")
            order_item_id = _parse_required_int(row, "order_item_id", min_value=1)
            product_id = _parse_required_str(row, "product_id")
            seller_id = _parse_required_str(row, "seller_id")
            shipping_limit = _parse_required_timestamp(row, "shipping_limit_date")
            price = _parse_required_decimal(row, "price", min_value=zero)
            freight_value = _parse_required_decimal(row, "freight_value", min_value=zero)
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue

        pk = (order_id, order_item_id)
        if pk in seen_keys:
            result.rejects.append(
                RejectRecord(table, idx, "duplicate_pk:order_id_order_item_id", row)
            )
            continue
        if order_id not in valid_order_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:order_id", row))
            continue
        if product_id not in valid_product_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:product_id", row))
            continue
        if seller_id not in valid_seller_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:seller_id", row))
            continue

        seen_keys.add(pk)
        result.valid_rows.append(
            (order_id, order_item_id, product_id, seller_id, shipping_limit, price, freight_value)
        )
    return result


def validate_order_payments(
    rows: Iterable[dict[str, str]],
    valid_order_ids: set[str],
) -> ValidationResult:
    """Validate order_payments rows (allowing zero payment_value per source data)."""
    table = "order_payments"
    result = ValidationResult()
    seen_keys: set[tuple[str, int]] = set()
    zero = Decimal("0")
    for idx, row in enumerate(rows, start=1):
        try:
            order_id = _parse_required_str(row, "order_id")
            payment_sequential = _parse_required_int(row, "payment_sequential", min_value=1)
            payment_type = _parse_required_str(row, "payment_type")
            payment_installments = _parse_required_int(row, "payment_installments", min_value=0)
            payment_value = _parse_required_decimal(row, "payment_value", min_value=zero)
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue

        pk = (order_id, payment_sequential)
        if pk in seen_keys:
            result.rejects.append(
                RejectRecord(table, idx, "duplicate_pk:order_id_payment_sequential", row)
            )
            continue
        if order_id not in valid_order_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:order_id", row))
            continue

        seen_keys.add(pk)
        result.valid_rows.append(
            (order_id, payment_sequential, payment_type, payment_installments, payment_value)
        )
    return result


def validate_order_reviews(
    rows: Iterable[dict[str, str]],
    valid_order_ids: set[str],
) -> ValidationResult:
    """Validate order_reviews rows using composite PK (review_id, order_id)."""
    table = "order_reviews"
    result = ValidationResult()
    seen_keys: set[tuple[str, str]] = set()
    for idx, row in enumerate(rows, start=1):
        try:
            review_id = _parse_required_str(row, "review_id")
            order_id = _parse_required_str(row, "order_id")
            review_score = _parse_required_int(row, "review_score")
            if review_score < 1 or review_score > 5:
                raise ValueError("out_of_range:review_score")
            comment_title = _parse_optional_str(row, "review_comment_title")
            comment_message = _parse_optional_str(row, "review_comment_message")
            creation_date = _parse_required_timestamp(row, "review_creation_date")
            answer_ts = _parse_required_timestamp(row, "review_answer_timestamp")
        except ValueError as exc:
            result.rejects.append(RejectRecord(table, idx, str(exc), row))
            continue

        pk = (review_id, order_id)
        if pk in seen_keys:
            result.rejects.append(RejectRecord(table, idx, "duplicate_pk:review_id_order_id", row))
            continue
        if order_id not in valid_order_ids:
            result.rejects.append(RejectRecord(table, idx, "fk_missing:order_id", row))
            continue

        seen_keys.add(pk)
        result.valid_rows.append(
            (
                review_id,
                order_id,
                review_score,
                comment_title,
                comment_message,
                creation_date,
                answer_ts,
            )
        )
    return result


def validate_geolocation_row(
    row: dict[str, str],
    row_index: int,
) -> tuple[tuple[Any, ...] | None, RejectRecord | None]:
    """Validate a single geolocation row so large files can be streamed safely."""
    try:
        zip_prefix = _parse_required_str(row, "geolocation_zip_code_prefix")
        lat = _parse_required_float(row, "geolocation_lat", -90.0, 90.0)
        lng = _parse_required_float(row, "geolocation_lng", -180.0, 180.0)
        city = _parse_required_str(row, "geolocation_city")
        state = _parse_state(row, "geolocation_state")
    except ValueError as exc:
        return None, RejectRecord("geolocation", row_index, str(exc), row)
    return (zip_prefix, lat, lng, city, state), None


def validate_geolocation(rows: Iterable[dict[str, str]]) -> ValidationResult:
    """Validate a sequence of geolocation rows."""
    result = ValidationResult()
    for idx, row in enumerate(rows, start=1):
        valid_row, reject = validate_geolocation_row(row, idx)
        if reject is not None:
            result.rejects.append(reject)
        elif valid_row is not None:
            result.valid_rows.append(valid_row)
    return result


def write_rejects(rejects: Iterable[RejectRecord], output_path: Path) -> None:
    """Write rejected rows and reasons to a CSV log file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["table", "row_index", "reason", "raw_row"])
        for rec in rejects:
            writer.writerow(
                [rec.table, rec.row_index, rec.reason, json.dumps(rec.raw_row, ensure_ascii=False)]
            )


def write_warnings(warnings: Iterable[WarningRecord], output_path: Path) -> None:
    """Write non-blocking data quality warnings to a CSV log file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["table", "row_index", "reason", "raw_row"])
        for rec in warnings:
            writer.writerow(
                [rec.table, rec.row_index, rec.reason, json.dumps(rec.raw_row, ensure_ascii=False)]
            )
