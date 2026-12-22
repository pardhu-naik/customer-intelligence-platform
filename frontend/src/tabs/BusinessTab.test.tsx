import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { clearQueryCache } from "../hooks/useCachedQuery";
import { BusinessTab } from "./BusinessTab";

function mockJson(payload: unknown): Response {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function installAnalyticsMock() {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input);
    if (url.endsWith("/analytics/monthly-revenue-growth")) {
      return Promise.resolve(
        mockJson({
          slug: "monthly-revenue-growth",
          query_file: "01_monthly_revenue_growth.sql",
          denominator_note: null,
          columns: [],
          row_count: 1,
          rows: [
            {
              purchase_month: "2018-05-01",
              order_count: 100,
              orders_with_items: 100,
              revenue: 1000,
              freight_value: 166.1,
              gross_revenue: 1166.1,
              prev_month_revenue: 900,
              mom_revenue_growth_pct: 11.11,
            },
            {
              purchase_month: "2018-09-01",
              order_count: 1,
              orders_with_items: 1,
              revenue: 145,
              freight_value: 21.46,
              gross_revenue: 166.46,
              prev_month_revenue: 1000,
              mom_revenue_growth_pct: -85.5,
            },
          ],
        }),
      );
    }
    if (url.endsWith("/analytics/late-delivery-monthly")) {
      return Promise.resolve(
        mockJson({
          slug: "late-delivery-monthly",
          query_file: "03_late_delivery_rate_monthly.sql",
          denominator_note:
            "Denominator: all delivered orders with a non-null delivery date.",
          columns: [],
          row_count: 1,
          rows: [
            {
              purchase_month: "2018-05-01",
              delivered_orders: 96469,
              late_orders: 7825,
              late_rate_pct: 8.11,
              avg_days_vs_estimate: -10,
            },
            {
              purchase_month: "2016-09-01",
              delivered_orders: 1,
              late_orders: 1,
              late_rate_pct: 100,
              avg_days_vs_estimate: 36,
            },
          ],
        }),
      );
    }
    if (url.endsWith("/analytics/late-delivery-review-score")) {
      return Promise.resolve(
        mockJson({
          slug: "late-delivery-review-score",
          query_file: "05_late_delivery_review_score.sql",
          denominator_note:
            "Denominator: reviewed delivered orders only.",
          columns: [],
          row_count: 2,
          rows: [
            {
              delivery_status: "late",
              reviewed_orders: 7661,
              order_share_pct: 7.99,
              avg_review_score: 2.567,
              median_review_score: 2,
              share_1_star_pct: 46.12,
              share_5_star_pct: 22.2,
            },
            {
              delivery_status: "on_time",
              reviewed_orders: 88163,
              order_share_pct: 92.01,
              avg_review_score: 4.294,
              median_review_score: 5,
              share_1_star_pct: 6.55,
              share_5_star_pct: 62.38,
            },
          ],
        }),
      );
    }
    if (url.endsWith("/analytics/top-categories")) {
      return Promise.resolve(
        mockJson({
          slug: "top-categories",
          query_file: "06_top_categories_revenue_freight.sql",
          denominator_note: null,
          columns: [],
          row_count: 1,
          rows: [
            {
              category_name: "health_beauty",
              order_count: 8800,
              items_sold: 9634,
              revenue: 1255695.13,
              freight_value: 181970.65,
              gross_revenue: 1437665.78,
              revenue_share_pct: 9.31,
              freight_share_of_price_pct: 14.49,
            },
          ],
        }),
      );
    }
    if (url.endsWith("/analytics/repeat-purchase-rate")) {
      return Promise.resolve(
        mockJson({
          slug: "repeat-purchase-rate",
          query_file: "07_repeat_purchase_rate.sql",
          denominator_note: null,
          columns: [],
          row_count: 1,
          rows: [
            {
              total_unique_customers: 94990,
              single_order_customers: 92102,
              repeat_customers: 2888,
              repeat_customer_rate_pct: 3.04,
              total_orders: 98207,
              orders_from_repeat_customers: 6105,
              repeat_order_share_pct: 6.22,
              avg_orders_per_customer: 1.0339,
              max_orders_by_customer: 16,
            },
          ],
        }),
      );
    }
    return Promise.resolve(
      mockJson({
        slug: "delivery-time-by-state",
        query_file: "10_delivery_time_by_customer_state.sql",
        denominator_note:
          "Denominator: all delivered orders with a non-null delivery date.",
        columns: [],
        row_count: 1,
        rows: [
          {
            customer_state: "AL",
            delivered_orders: 397,
            p50_delivery_days: 22.33,
            p90_delivery_days: 39.45,
            avg_delivery_days: 24.54,
            late_rate_pct: 23.93,
          },
        ],
      }),
    );
  });
}

describe("BusinessTab", () => {
  beforeEach(() => {
    clearQueryCache();
    vi.restoreAllMocks();
  });

  it("renders KPI strip, both late-delivery denominators, and 5 charts", async () => {
    const fetchSpy = installAnalyticsMock();
    const { unmount } = render(<BusinessTab />);

    await waitFor(() => {
      expect(screen.getByText("Business Overview")).toBeInTheDocument();
    });

    expect(screen.getByText("8.11% / 7.99%")).toBeInTheDocument();
    expect(screen.getByText(/All delivered: 7,826 \/ 96,470/)).toBeInTheDocument();
    expect(screen.getByText(/Reviewed only: 7,661 \/ 95,824/)).toBeInTheDocument();
    expect(screen.getByText("3.04%")).toBeInTheDocument();
    expect(screen.getByText(/1\. Monthly Revenue/)).toBeInTheDocument();
    expect(screen.getByText(/2018-09 \(1\)/)).toBeInTheDocument();
    expect(screen.getByText(/2016-09 \(1\)/)).toBeInTheDocument();
    expect(screen.getByText(/5\. Delivery Time Distribution/)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(6);

    // Remounting reads from the in-memory cache without re-fetching.
    unmount();
    render(<BusinessTab />);
    await waitFor(() => {
      expect(screen.getByText("Business Overview")).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(6);
  });
});
