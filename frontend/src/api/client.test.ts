import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  fetchAnalytics,
  fetchModelEvaluation,
  submitPrediction,
} from "./client";

describe("API client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("fetches typed analytics payloads", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          slug: "repeat-purchase-rate",
          query_file: "07_repeat_purchase_rate.sql",
          denominator_note: null,
          columns: ["repeat_customer_rate_pct"],
          row_count: 1,
          rows: [{ repeat_customer_rate_pct: 3.04 }],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const data = await fetchAnalytics<{ repeat_customer_rate_pct: number }>(
      "repeat-purchase-rate",
    );
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(data.rows[0].repeat_customer_rate_pct).toBe(3.04);
  });

  it("parses FastAPI 422 validation error arrays into ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: [
            {
              loc: ["body", "total_price"],
              msg: "Input should be greater than or equal to 0",
            },
          ],
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      submitPrediction({
        total_price: -1,
        total_freight: 10,
        num_items: 1,
        num_distinct_products: 1,
        num_sellers: 1,
        total_weight_g: null,
        max_weight_g: null,
        total_volume_cm3: null,
        avg_photos_qty: null,
        primary_category: "health_beauty",
        customer_state: "SP",
        seller_state: "RJ",
        seller_customer_distance_km: null,
        purchase_month: 5,
        purchase_dayofweek: 2,
        purchase_hour: 14,
        estimated_delivery_days: 12,
        primary_payment_type: "credit_card",
        max_installments: null,
        total_payment_value: null,
      }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      detail: "total_price: Input should be greater than or equal to 0",
    });
  });

  it("raises ApiError with status 503 when model evaluation is unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ detail: "Model evaluation artifacts are unavailable" }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(fetchModelEvaluation()).rejects.toBeInstanceOf(ApiError);
  });
});
