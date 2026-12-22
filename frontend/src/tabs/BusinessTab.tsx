import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchAnalytics } from "../api/client";
import { ErrorBanner } from "../components/ErrorBanner";
import { KpiCard } from "../components/KpiCard";
import { LoadingState } from "../components/LoadingState";
import { useCachedQuery } from "../hooks/useCachedQuery";
import type {
  AnalyticsQueryResponse,
  DeliveryTimeStateRow,
  MonthlyLateRow,
  MonthlyRevenueRow,
  RepeatPurchaseRow,
  ReviewScoreRow,
  TopCategoryRow,
} from "../types/api";

interface BusinessDataBundle {
  revenue: AnalyticsQueryResponse<MonthlyRevenueRow>;
  lateMonthly: AnalyticsQueryResponse<MonthlyLateRow>;
  reviews: AnalyticsQueryResponse<ReviewScoreRow>;
  categories: AnalyticsQueryResponse<TopCategoryRow>;
  repeat: AnalyticsQueryResponse<RepeatPurchaseRow>;
  deliveryByState: AnalyticsQueryResponse<DeliveryTimeStateRow>;
}

async function loadBusinessData(): Promise<BusinessDataBundle> {
  const [revenue, lateMonthly, reviews, categories, repeat, deliveryByState] =
    await Promise.all([
      fetchAnalytics<MonthlyRevenueRow>("monthly-revenue-growth"),
      fetchAnalytics<MonthlyLateRow>("late-delivery-monthly"),
      fetchAnalytics<ReviewScoreRow>("late-delivery-review-score"),
      fetchAnalytics<TopCategoryRow>("top-categories"),
      fetchAnalytics<RepeatPurchaseRow>("repeat-purchase-rate"),
      fetchAnalytics<DeliveryTimeStateRow>("delivery-time-by-state"),
    ]);
  return { revenue, lateMonthly, reviews, categories, repeat, deliveryByState };
}

function formatBRL(value: number): string {
  return `R$ ${value.toLocaleString("en-US", {
    maximumFractionDigits: 0,
  })}`;
}

export function BusinessTab() {
  const { data, error, loading, refresh } = useCachedQuery(
    "business-overview",
    loadBusinessData,
  );

  if (loading) {
    return <LoadingState label="Loading live analytics from PostgreSQL..." />;
  }
  if (error || !data) {
    return (
      <ErrorBanner
        message={error?.message ?? "Unable to load business analytics."}
        onRetry={refresh}
      />
    );
  }

  const totalRevenue = data.revenue.rows.reduce((sum, r) => sum + r.revenue, 0);
  const totalFreight = data.revenue.rows.reduce(
    (sum, r) => sum + r.freight_value,
    0,
  );
  const totalGross = data.revenue.rows.reduce(
    (sum, r) => sum + r.gross_revenue,
    0,
  );
  const freightPctOfRev =
    totalRevenue > 0 ? ((totalFreight / totalRevenue) * 100).toFixed(2) : "0.00";

  const totalDelivered = data.lateMonthly.rows.reduce(
    (sum, r) => sum + r.delivered_orders,
    0,
  );
  const totalLate = data.lateMonthly.rows.reduce(
    (sum, r) => sum + r.late_orders,
    0,
  );
  const allDeliveredLatePct =
    totalDelivered > 0 ? ((totalLate / totalDelivered) * 100).toFixed(2) : "0.00";

  const totalReviewed = data.reviews.rows.reduce(
    (sum, r) => sum + r.reviewed_orders,
    0,
  );
  const lateReviewedRow = data.reviews.rows.find(
    (r) => r.delivery_status === "late",
  );
  const reviewedLatePct =
    lateReviewedRow && totalReviewed > 0
      ? ((lateReviewedRow.reviewed_orders / totalReviewed) * 100).toFixed(2)
      : "0.00";

  const repeatRow = data.repeat.rows[0];
  const top10Categories = data.categories.rows.slice(0, 10);
  const slowest12States = data.deliveryByState.rows.slice(0, 12);

  // Exclude partial boundary months (< 50 orders with items) from revenue trend chart
  // while keeping KPI totals across all rows.
  const MIN_REVENUE_MONTH_ORDERS = 50;
  const revenueChartRows = data.revenue.rows.filter(
    (r) => r.orders_with_items >= MIN_REVENUE_MONTH_ORDERS,
  );
  const excludedRevenueMonths = data.revenue.rows.filter(
    (r) => r.orders_with_items < MIN_REVENUE_MONTH_ORDERS,
  );

  // Hide low-volume months (< 100 delivered orders) from the late-rate chart so
  // single-order months (e.g. 100% late in Sep 2016) do not distort the scale.
  const MIN_LATE_MONTH_ORDERS = 100;
  const lateChartRows = data.lateMonthly.rows.filter(
    (r) => r.delivered_orders >= MIN_LATE_MONTH_ORDERS,
  );
  const excludedLateMonths = data.lateMonthly.rows.filter(
    (r) => r.delivered_orders < MIN_LATE_MONTH_ORDERS,
  );
  const lastPlottedRevenueMonth =
    revenueChartRows.length > 0
      ? revenueChartRows[revenueChartRows.length - 1].purchase_month.slice(0, 7)
      : "—";

  return (
    <div>
      <div className="section-header">
        <div>
          <h2>Business Overview</h2>
          <p className="subtitle">
            Cached in memory after fetch so switching tabs does not re-query
            PostgreSQL.
          </p>
        </div>
        <button type="button" className="btn" onClick={refresh}>
          Refresh Data
        </button>
      </div>

      <div className="kpi-grid">
        <KpiCard
          label="Merchandise Revenue"
          value={formatBRL(totalRevenue)}
          note="Primary measure: SUM(price), excl. canceled & unavailable"
        />
        <KpiCard
          label="Gross Revenue"
          value={formatBRL(totalGross)}
          note={`Includes freight (${freightPctOfRev}% of merchandise revenue)`}
        />
        <KpiCard
          label="Late-Delivery Rate (All vs. Reviewed)"
          value={`${allDeliveredLatePct}% / ${reviewedLatePct}%`}
          note={`All delivered: ${totalLate.toLocaleString()} / ${totalDelivered.toLocaleString()} · Reviewed only: ${(lateReviewedRow?.reviewed_orders ?? 0).toLocaleString()} / ${totalReviewed.toLocaleString()}`}
        />
        <KpiCard
          label="Repeat-Purchase Rate"
          value={`${(repeatRow?.repeat_customer_rate_pct ?? 0).toFixed(2)}%`}
          note={`${(repeatRow?.repeat_customers ?? 0).toLocaleString()} / ${(repeatRow?.total_unique_customers ?? 0).toLocaleString()} unique buyers (customer_unique_id)`}
        />
      </div>

      <div className="chart-grid">
        <div className="card chart-card">
          <h3>1. Monthly Revenue &amp; Gross Spend</h3>
          <p className="chart-caption">
            Merchandise revenue (bars) vs. gross revenue incl. freight (line).
            {excludedRevenueMonths.length > 0 && (
              <>
                {" "}
                Excluded partial months (&lt; {MIN_REVENUE_MONTH_ORDERS} orders):{" "}
                {excludedRevenueMonths
                  .map(
                    (m) =>
                      `${m.purchase_month.slice(0, 7)} (${m.orders_with_items})`,
                  )
                  .join(", ")}
                . KPI totals still include all rows. Last plotted month:{" "}
                <strong>
                  {lastPlottedRevenueMonth}
                  {lastPlottedRevenueMonth === "2018-08" ? "*" : ""}
                </strong>
                {lastPlottedRevenueMonth === "2018-08" && (
                  <>
                    {" "}
                    (*partial month: dataset ends 2018-08-29; last complete
                    calendar month is 2018-07).
                  </>
                )}
              </>
            )}
          </p>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={revenueChartRows}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="purchase_month"
                  tickFormatter={(v: string) =>
                    v.slice(0, 7) === "2018-08" ? "2018-08*" : v.slice(0, 7)
                  }
                  fontSize={11}
                />
                <YAxis
                  tickFormatter={(v: number) => `${Math.round(v / 1000)}k`}
                  fontSize={11}
                />
                <Tooltip />
                <Legend />
                <Bar dataKey="revenue" name="Revenue (R$)" fill="#2563eb" />
                <Line
                  type="monotone"
                  dataKey="gross_revenue"
                  name="Gross (R$)"
                  stroke="#0f766e"
                  strokeWidth={2}
                  dot={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card chart-card">
          <h3>2. Monthly Late-Delivery Rate (%)</h3>
          <p className="chart-caption">
            {data.lateMonthly.denominator_note ??
              "Denominator: all delivered orders."}
            {excludedLateMonths.length > 0 && (
              <>
                {" "}
                Hidden low-volume months (&lt; {MIN_LATE_MONTH_ORDERS} delivered
                orders):{" "}
                {excludedLateMonths
                  .map(
                    (m) =>
                      `${m.purchase_month.slice(0, 7)} (${m.delivered_orders})`,
                  )
                  .join(", ")}
                .
              </>
            )}{" "}
            (*2018-08 is partial; delivered orders end 2018-08-29.)
          </p>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={lateChartRows}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="purchase_month"
                  tickFormatter={(v: string) =>
                    v.slice(0, 7) === "2018-08" ? "2018-08*" : v.slice(0, 7)
                  }
                  fontSize={11}
                />
                <YAxis unit="%" fontSize={11} />
                <Tooltip />
                <Line
                  type="monotone"
                  dataKey="late_rate_pct"
                  name="Late Rate (%)"
                  stroke="#be123c"
                  strokeWidth={2}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card chart-card">
          <h3>3. Review Score Impact: Late vs. On-Time</h3>
          <p className="chart-caption">
            {data.reviews.denominator_note ??
              "Denominator: reviewed delivered orders only."}
          </p>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.reviews.rows}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="delivery_status" fontSize={12} />
                <YAxis fontSize={11} />
                <Tooltip />
                <Legend />
                <Bar
                  dataKey="share_1_star_pct"
                  name="1-Star Share (%)"
                  fill="#be123c"
                />
                <Bar
                  dataKey="share_5_star_pct"
                  name="5-Star Share (%)"
                  fill="#0f766e"
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card chart-card">
          <h3>4. Top 10 Categories: Revenue &amp; Freight Share</h3>
          <p className="chart-caption">
            Merchandise revenue (left axis) and freight as % of price (right
            axis).
          </p>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={top10Categories}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="category_name"
                  angle={-25}
                  textAnchor="end"
                  height={64}
                  fontSize={10}
                />
                <YAxis
                  yAxisId="left"
                  tickFormatter={(v: number) => `${Math.round(v / 1000)}k`}
                  fontSize={11}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  unit="%"
                  fontSize={11}
                />
                <Tooltip />
                <Legend />
                <Bar
                  yAxisId="left"
                  dataKey="revenue"
                  name="Revenue (R$)"
                  fill="#2563eb"
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="freight_share_of_price_pct"
                  name="Freight % of Price"
                  stroke="#b45309"
                  strokeWidth={2}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card chart-card">
        <h3>5. Delivery Time Distribution (p50 &amp; p90 Days) — Slowest 12 States</h3>
        <p className="chart-caption">
          {data.deliveryByState.denominator_note ??
            "Denominator: all delivered orders."}
        </p>
        <div className="chart-container">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={slowest12States}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="customer_state" fontSize={12} />
              <YAxis unit="d" fontSize={11} />
              <Tooltip />
              <Legend />
              <Bar
                dataKey="p50_delivery_days"
                name="Median (p50 days)"
                fill="#0f766e"
              />
              <Bar
                dataKey="p90_delivery_days"
                name="p90 (days)"
                fill="#2563eb"
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <p className="kpi-note" style={{ marginTop: 16 }}>
        Phase 5b roadmap: worst sellers table, AOV &amp; items trend, monthly
        cohort retention heatmap, and payment method mix.
      </p>
    </div>
  );
}
