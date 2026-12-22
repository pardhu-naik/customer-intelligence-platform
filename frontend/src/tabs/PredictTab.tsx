import { useState, type FormEvent } from "react";
import { ApiError, submitPrediction } from "../api/client";
import { ErrorBanner } from "../components/ErrorBanner";
import {
  BRAZIL_STATES,
  PAYMENT_TYPES,
  type PaymentType,
  type PredictionRequest,
  type PredictionResponse,
} from "../types/api";

const CATEGORY_REGEX = /^[a-z0-9_]+$/;

const INITIAL_FORM = {
  total_price: "120",
  total_freight: "20",
  num_items: "1",
  num_distinct_products: "1",
  num_sellers: "1",
  total_weight_g: "500",
  max_weight_g: "500",
  total_volume_cm3: "2000",
  avg_photos_qty: "2",
  primary_category: "health_beauty",
  customer_state: "SP",
  seller_state: "RJ",
  seller_customer_distance_km: "360",
  purchase_month: "5",
  purchase_dayofweek: "2",
  purchase_hour: "14",
  estimated_delivery_days: "12",
  primary_payment_type: "credit_card" as PaymentType,
  max_installments: "3",
  total_payment_value: "140",
};

function parseOptionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (trimmed === "") return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : null;
}

export function PredictTab() {
  const [form, setForm] = useState(INITIAL_FORM);
  const [categoryError, setCategoryError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [result, setResult] = useState<PredictionResponse | null>(null);

  function updateField<K extends keyof typeof INITIAL_FORM>(
    key: K,
    value: (typeof INITIAL_FORM)[K],
  ) {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (key === "primary_category") {
      const text = String(value).trim();
      if (!text || text.length > 100 || !CATEGORY_REGEX.test(text)) {
        setCategoryError(
          "Use 1-100 lowercase letters, digits, or underscores only.",
        );
      } else {
        setCategoryError(null);
      }
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setApiError(null);

    const cat = form.primary_category.trim();
    if (!cat || cat.length > 100 || !CATEGORY_REGEX.test(cat)) {
      setCategoryError(
        "Use 1-100 lowercase letters, digits, or underscores only.",
      );
      return;
    }

    const payload: PredictionRequest = {
      total_price: Number(form.total_price),
      total_freight: Number(form.total_freight),
      num_items: Number(form.num_items),
      num_distinct_products: Number(form.num_distinct_products),
      num_sellers: Number(form.num_sellers),
      total_weight_g: parseOptionalNumber(form.total_weight_g),
      max_weight_g: parseOptionalNumber(form.max_weight_g),
      total_volume_cm3: parseOptionalNumber(form.total_volume_cm3),
      avg_photos_qty: parseOptionalNumber(form.avg_photos_qty),
      primary_category: cat,
      customer_state: form.customer_state,
      seller_state: form.seller_state,
      seller_customer_distance_km: parseOptionalNumber(
        form.seller_customer_distance_km,
      ),
      purchase_month: Number(form.purchase_month),
      purchase_dayofweek: Number(form.purchase_dayofweek),
      purchase_hour: Number(form.purchase_hour),
      estimated_delivery_days: Number(form.estimated_delivery_days),
      primary_payment_type: form.primary_payment_type,
      max_installments: parseOptionalNumber(form.max_installments),
      total_payment_value: parseOptionalNumber(form.total_payment_value),
    };

    setSubmitting(true);
    try {
      const response = await submitPrediction(payload);
      setResult(response);
    } catch (err) {
      setResult(null);
      if (err instanceof ApiError) {
        setApiError(`HTTP ${err.status}: ${err.detail}`);
      } else {
        setApiError(err instanceof Error ? err.message : "Prediction failed.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  const probPct = result ? Math.min(100, Math.max(0, result.probability * 100)) : 0;
  const thrPct = result ? Math.min(100, Math.max(0, result.threshold * 100)) : 0;

  return (
    <div className="card">
      <div className="section-header">
        <div>
          <h2>Late-Delivery Risk Predictor</h2>
          <p className="subtitle">
            Submits purchase-time attributes to <code>POST /predict</code>.
            Derived features (<code>freight_ratio</code>,{" "}
            <code>same_state</code>) are computed server-side.
          </p>
        </div>
      </div>

      {apiError && <ErrorBanner message={apiError} />}

      <form onSubmit={handleSubmit}>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="total_price">Total Price (R$)</label>
            <input
              id="total_price"
              type="number"
              step="0.01"
              min="0"
              required
              value={form.total_price}
              onChange={(e) => updateField("total_price", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="total_freight">Total Freight (R$)</label>
            <input
              id="total_freight"
              type="number"
              step="0.01"
              min="0"
              required
              value={form.total_freight}
              onChange={(e) => updateField("total_freight", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="estimated_delivery_days">
              Estimated Delivery (days)
            </label>
            <input
              id="estimated_delivery_days"
              type="number"
              step="0.5"
              min="0.5"
              max="365"
              required
              value={form.estimated_delivery_days}
              onChange={(e) =>
                updateField("estimated_delivery_days", e.target.value)
              }
            />
          </div>
          <div className="field">
            <label htmlFor="primary_category">Primary Category</label>
            <input
              id="primary_category"
              type="text"
              maxLength={100}
              required
              value={form.primary_category}
              onChange={(e) => updateField("primary_category", e.target.value)}
            />
            {categoryError ? (
              <div className="field-error">{categoryError}</div>
            ) : (
              <div className="field-hint">Lowercase letters, digits, _</div>
            )}
          </div>
          <div className="field">
            <label htmlFor="customer_state">Customer State</label>
            <select
              id="customer_state"
              value={form.customer_state}
              onChange={(e) => updateField("customer_state", e.target.value)}
            >
              {BRAZIL_STATES.map((uf) => (
                <option key={uf} value={uf}>
                  {uf}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="seller_state">Seller State</label>
            <select
              id="seller_state"
              value={form.seller_state}
              onChange={(e) => updateField("seller_state", e.target.value)}
            >
              {BRAZIL_STATES.map((uf) => (
                <option key={uf} value={uf}>
                  {uf}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="seller_customer_distance_km">Distance (km)</label>
            <input
              id="seller_customer_distance_km"
              type="number"
              step="1"
              min="0"
              max="20040"
              value={form.seller_customer_distance_km}
              onChange={(e) =>
                updateField("seller_customer_distance_km", e.target.value)
              }
            />
          </div>
          <div className="field">
            <label htmlFor="primary_payment_type">Payment Type</label>
            <select
              id="primary_payment_type"
              value={form.primary_payment_type}
              onChange={(e) =>
                updateField(
                  "primary_payment_type",
                  e.target.value as PaymentType,
                )
              }
            >
              {PAYMENT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="num_items">Items</label>
            <input
              id="num_items"
              type="number"
              min="1"
              required
              value={form.num_items}
              onChange={(e) => updateField("num_items", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="num_distinct_products">Distinct Products</label>
            <input
              id="num_distinct_products"
              type="number"
              min="1"
              required
              value={form.num_distinct_products}
              onChange={(e) =>
                updateField("num_distinct_products", e.target.value)
              }
            />
          </div>
          <div className="field">
            <label htmlFor="num_sellers">Sellers</label>
            <input
              id="num_sellers"
              type="number"
              min="1"
              required
              value={form.num_sellers}
              onChange={(e) => updateField("num_sellers", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="purchase_month">Purchase Month (1-12)</label>
            <input
              id="purchase_month"
              type="number"
              min="1"
              max="12"
              required
              value={form.purchase_month}
              onChange={(e) => updateField("purchase_month", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="purchase_dayofweek">Day of Week (0=Mon)</label>
            <input
              id="purchase_dayofweek"
              type="number"
              min="0"
              max="6"
              required
              value={form.purchase_dayofweek}
              onChange={(e) =>
                updateField("purchase_dayofweek", e.target.value)
              }
            />
          </div>
          <div className="field">
            <label htmlFor="purchase_hour">Purchase Hour (0-23)</label>
            <input
              id="purchase_hour"
              type="number"
              min="0"
              max="23"
              required
              value={form.purchase_hour}
              onChange={(e) => updateField("purchase_hour", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="total_weight_g">Total Weight (g)</label>
            <input
              id="total_weight_g"
              type="number"
              min="0"
              value={form.total_weight_g}
              onChange={(e) => updateField("total_weight_g", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="max_weight_g">Max Item Weight (g)</label>
            <input
              id="max_weight_g"
              type="number"
              min="0"
              value={form.max_weight_g}
              onChange={(e) => updateField("max_weight_g", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="total_volume_cm3">Total Volume (cm³)</label>
            <input
              id="total_volume_cm3"
              type="number"
              min="0"
              value={form.total_volume_cm3}
              onChange={(e) => updateField("total_volume_cm3", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="avg_photos_qty">Avg Photos Qty</label>
            <input
              id="avg_photos_qty"
              type="number"
              step="0.5"
              min="0"
              value={form.avg_photos_qty}
              onChange={(e) => updateField("avg_photos_qty", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="max_installments">Max Installments</label>
            <input
              id="max_installments"
              type="number"
              min="0"
              max="48"
              value={form.max_installments}
              onChange={(e) => updateField("max_installments", e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="total_payment_value">Total Payment (R$)</label>
            <input
              id="total_payment_value"
              type="number"
              step="0.01"
              min="0"
              value={form.total_payment_value}
              onChange={(e) =>
                updateField("total_payment_value", e.target.value)
              }
            />
          </div>
        </div>

        <button
          type="submit"
          className="btn btn-primary"
          disabled={submitting || categoryError !== null}
        >
          {submitting ? "Scoring Order..." : "Predict Late-Delivery Risk"}
        </button>
      </form>

      {result && (
        <div
          className={`prediction-result ${
            result.prediction === 1 ? "late" : "on-time"
          }`}
          role="region"
          aria-label="Prediction Result"
        >
          <div className="section-header" style={{ marginBottom: 4 }}>
            <h3 style={{ margin: 0 }}>
              {result.prediction === 1
                ? "Flagged: Elevated Late-Delivery Risk"
                : "Likely On Time"}
            </h3>
            <span className="status-badge">Model {result.model_version}</span>
          </div>
          <p style={{ margin: "4px 0" }}>
            Predicted late probability:{" "}
            <strong>{(result.probability * 100).toFixed(2)}%</strong> · Decision
            threshold: <strong>{(result.threshold * 100).toFixed(3)}%</strong>
          </p>
          <div className="prob-bar-track">
            <div
              className={`prob-bar-fill ${
                result.prediction === 1 ? "late" : ""
              }`}
              style={{ width: `${probPct}%` }}
            />
            <div
              className="prob-bar-threshold"
              style={{ left: `${thrPct}%` }}
              title={`Decision threshold ${(result.threshold * 100).toFixed(3)}%`}
            />
          </div>
          <p className="kpi-note">
            Vertical marker indicates the validation-tuned threshold (
            {result.threshold}). Remember precision is modest — use this for
            low-cost proactive communication, not punitive actions.
          </p>
        </div>
      )}
    </div>
  );
}
