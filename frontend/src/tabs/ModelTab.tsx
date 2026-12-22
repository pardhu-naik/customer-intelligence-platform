import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchModelEvaluation } from "../api/client";
import { DataTable, type ColumnDef } from "../components/DataTable";
import { ErrorBanner } from "../components/ErrorBanner";
import { KpiCard } from "../components/KpiCard";
import { LoadingState } from "../components/LoadingState";
import { useCachedQuery } from "../hooks/useCachedQuery";
import type { ModelMetrics, SplitSummary } from "../types/api";

interface NamedMetricRow extends ModelMetrics {
  model: string;
}

interface NamedSplitRow extends SplitSummary {
  split: string;
}

function toMetricRows(
  record: Record<string, ModelMetrics>,
): NamedMetricRow[] {
  return Object.entries(record).map(([model, metrics]) => ({
    model,
    ...metrics,
  }));
}

function fmt(val: number | null | undefined, digits = 4): string {
  return typeof val === "number" ? val.toFixed(digits) : "—";
}

function formatFeatureLabel(raw: string): string {
  if (raw.startsWith("cat__seller_state_")) {
    return `Seller State: ${raw.slice("cat__seller_state_".length)}`;
  }
  if (raw.startsWith("cat__customer_state_")) {
    return `Customer State: ${raw.slice("cat__customer_state_".length)}`;
  }
  if (raw.startsWith("cat__primary_payment_type_")) {
    const payment = raw
      .slice("cat__primary_payment_type_".length)
      .replaceAll("_", " ");
    return `Payment: ${payment}`;
  }
  if (raw.startsWith("cat__primary_category_")) {
    const category = raw
      .slice("cat__primary_category_".length)
      .replaceAll("_", " ");
    return `Category: ${category}`;
  }
  if (raw.startsWith("num__")) {
    return raw
      .slice("num__".length)
      .split("_")
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }
  return raw;
}

export function ModelTab() {
  const { data, error, loading, refresh } = useCachedQuery(
    "model-evaluation",
    fetchModelEvaluation,
  );

  if (loading) {
    return <LoadingState label="Loading model evaluation artifacts..." />;
  }
  if (error || !data) {
    return (
      <ErrorBanner
        message={
          error?.message ?? "Unable to load GET /model/evaluation artifacts."
        }
        onRetry={refresh}
      />
    );
  }

  const { evaluation, metadata } = data;
  const testMetrics = evaluation.test_final_selected_model;
  const testNaive = evaluation.test_naive_baseline;

  const splitRows: NamedSplitRow[] = [
    { split: "train (70%)", ...evaluation.splits.train },
    { split: "validation (15%)", ...evaluation.splits.validation },
    { split: "test (15%, once)", ...evaluation.splits.test },
  ];

  const valFullRows = toMetricRows(
    evaluation.validation_with_estimated_delivery_days,
  );
  const valNoEstRows = toMetricRows(
    evaluation.validation_without_estimated_delivery_days,
  );
  const testComparisonRows: NamedMetricRow[] = [
    { model: `${evaluation.selected_model} (selected)`, ...testMetrics },
    { model: "naive_always_on_time", ...testNaive },
  ];

  const calibrationPoints =
    testMetrics.calibration_curve.mean_predicted_prob.map((pred, idx) => {
      const count = testMetrics.calibration_curve.bin_counts?.[idx] ?? null;
      return {
        mean_predicted_prob: pred,
        fraction_of_positives:
          testMetrics.calibration_curve.fraction_of_positives[idx] ?? 0,
        count,
        unreliable: count !== null && count < 30,
        ideal: pred,
      };
    });

  const featureImportanceRows = evaluation.feature_importance_top_20.map(
    (item) => ({
      ...item,
      label: formatFeatureLabel(item.feature),
      isNumeric: item.feature.startsWith("num__"),
    }),
  );

  const numericFeatures = featureImportanceRows.filter((f) => f.isNumeric);
  const categoricalFeatures = featureImportanceRows.filter((f) => !f.isNumeric);
  const isLinearModel = evaluation.selected_model.startsWith("logreg");

  const metricColumns: ColumnDef<NamedMetricRow>[] = [
    { key: "model", header: "Model", render: (r) => r.model },
    { key: "roc_auc", header: "ROC-AUC", render: (r) => fmt(r.roc_auc) },
    { key: "pr_auc", header: "PR-AUC", render: (r) => fmt(r.pr_auc) },
    { key: "brier", header: "Brier", render: (r) => fmt(r.brier_score) },
    { key: "threshold", header: "Thr", render: (r) => fmt(r.threshold) },
    { key: "precision", header: "Precision", render: (r) => fmt(r.precision) },
    { key: "recall", header: "Recall", render: (r) => fmt(r.recall) },
    { key: "f1", header: "F1", render: (r) => fmt(r.f1) },
    {
      key: "p50",
      header: "Prec@50%Rec",
      render: (r) => fmt(r.precision_at_50_recall.precision),
    },
  ];

  const splitColumns: ColumnDef<NamedSplitRow>[] = [
    { key: "split", header: "Split", render: (r) => r.split },
    {
      key: "range",
      header: "Date Range",
      render: (r) => `${r.start_date.slice(0, 10)} → ${r.end_date.slice(0, 10)}`,
    },
    {
      key: "rows",
      header: "Rows",
      render: (r) => r.n_rows.toLocaleString(),
    },
    {
      key: "pos",
      header: "Late Count",
      render: (r) => r.positive_count.toLocaleString(),
    },
    {
      key: "rate",
      header: "Late Rate",
      render: (r) => `${(r.positive_rate * 100).toFixed(2)}%`,
    },
  ];

  return (
    <div>
      <div className="section-header">
        <div>
          <h2>Model Performance &amp; Diagnostics</h2>
          <p className="subtitle">
            Loaded live from <code>GET /model/evaluation</code> · trained{" "}
            {metadata.trained_at}
          </p>
        </div>
        <button type="button" className="btn" onClick={refresh}>
          Refresh Artifacts
        </button>
      </div>

      <div className="kpi-grid">
        <KpiCard
          label="Selected Model"
          value={evaluation.selected_model}
          note={`Version ${evaluation.model_version} · seed ${evaluation.random_state}`}
        />
        <KpiCard
          label="Holdout Test ROC-AUC"
          value={fmt(testMetrics.roc_auc)}
          note={`Naive baseline: ${fmt(testNaive.roc_auc)}`}
        />
        <KpiCard
          label="Holdout Test PR-AUC"
          value={fmt(testMetrics.pr_auc)}
          note={`Naive baseline: ${fmt(testNaive.pr_auc)}`}
        />
        <KpiCard
          label="Validation Threshold"
          value={fmt(evaluation.selected_threshold, 5)}
          note={`Selected on validation (${(evaluation.splits.validation.positive_rate * 100).toFixed(2)}% base rate)`}
        />
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3>Chronological Split (70% / 15% / 15%)</h3>
        <DataTable
          columns={splitColumns}
          rows={splitRows}
          rowKey={(r) => r.split}
        />
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3>Validation Comparison — With estimated_delivery_days</h3>
        <p className="chart-caption">
          Winner chosen strictly by validation PR-AUC. Threshold tuned per model
          to maximize validation F1.
        </p>
        <DataTable
          columns={metricColumns}
          rows={valFullRows}
          rowKey={(r) => r.model}
          highlightRow={(r) => r.model === evaluation.selected_model}
        />
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3>Validation Ablation — Without estimated_delivery_days</h3>
        <p className="chart-caption">
          Evaluated on validation only so the holdout test set stays untouched
          until final scoring.
        </p>
        <DataTable
          columns={metricColumns}
          rows={valNoEstRows}
          rowKey={(r) => r.model}
        />
      </div>

      <div className="chart-grid">
        <div className="card">
          <h3>Final Holdout Test vs. Naive Baseline (Touched Once)</h3>
          <DataTable
            columns={metricColumns}
            rows={testComparisonRows}
            rowKey={(r) => r.model}
            highlightRow={(r) => r.model.startsWith(evaluation.selected_model)}
          />
          <h4 style={{ marginTop: 20, marginBottom: 8 }}>
            Confusion Matrix (Test, thr {fmt(evaluation.selected_threshold, 5)})
          </h4>
          <div className="confusion-grid">
            <div className="confusion-cell good">
              <strong>{testMetrics.confusion_matrix.tn.toLocaleString()}</strong>
              <span>True Negative (On Time)</span>
            </div>
            <div className="confusion-cell warn">
              <strong>{testMetrics.confusion_matrix.fp.toLocaleString()}</strong>
              <span>False Positive</span>
            </div>
            <div className="confusion-cell warn">
              <strong>{testMetrics.confusion_matrix.fn.toLocaleString()}</strong>
              <span>False Negative (Missed)</span>
            </div>
            <div className="confusion-cell good">
              <strong>{testMetrics.confusion_matrix.tp.toLocaleString()}</strong>
              <span>True Positive (Late)</span>
            </div>
          </div>
        </div>

        <div className="card chart-card">
          <h3>Calibration Curve &amp; Bin Counts (Holdout Test)</h3>
          <p className="chart-caption">
            Predicted probability vs. observed late rate (Brier:{" "}
            {fmt(testMetrics.brier_score)} vs. naive {fmt(testNaive.brier_score)}
            ). <strong>Amber hollow dots</strong> mark bins with{" "}
            <code>n &lt; 30</code> (unreliable due to tiny sample size).
          </p>
          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={calibrationPoints}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="mean_predicted_prob"
                  type="number"
                  domain={[0, 1]}
                  fontSize={11}
                />
                <YAxis domain={[0, 1]} fontSize={11} />
                <Tooltip
                  formatter={(value: number, name: string) => [
                    value.toFixed(4),
                    name,
                  ]}
                  labelFormatter={(_, payload) => {
                    const row = payload?.[0]?.payload as
                      | {
                          mean_predicted_prob: number;
                          count: number | null;
                          unreliable: boolean;
                        }
                      | undefined;
                    if (!row) return "";
                    const tag = row.unreliable ? " — UNRELIABLE" : "";
                    return `Mean pred: ${row.mean_predicted_prob.toFixed(3)}${row.count !== null ? ` (n=${row.count.toLocaleString()}${tag})` : ""}`;
                  }}
                />
                <Legend />
                <Line
                  type="monotone"
                  dataKey="fraction_of_positives"
                  name="Observed Late Rate"
                  stroke="#2563eb"
                  strokeWidth={2}
                  dot={(props) => {
                    const { cx, cy, payload } = props as {
                      cx?: number;
                      cy?: number;
                      payload?: { unreliable?: boolean };
                    };
                    if (typeof cx !== "number" || typeof cy !== "number") {
                      return <g />;
                    }
                    if (payload?.unreliable) {
                      return (
                        <circle
                          key={`dot-${cx}-${cy}`}
                          cx={cx}
                          cy={cy}
                          r={5}
                          fill="#fffbeb"
                          stroke="#b45309"
                          strokeWidth={2}
                        />
                      );
                    }
                    return (
                      <circle
                        key={`dot-${cx}-${cy}`}
                        cx={cx}
                        cy={cy}
                        r={4}
                        fill="#2563eb"
                        stroke="#2563eb"
                      />
                    );
                  }}
                />
                <ReferenceLine
                  segment={[
                    { x: 0, y: 0 },
                    { x: 1, y: 1 },
                  ]}
                  stroke="#94a3b8"
                  strokeDasharray="4 4"
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mean Pred Prob</th>
                  <th>Observed Late Rate</th>
                  <th>Sample Count (n)</th>
                  <th>Reliability</th>
                </tr>
              </thead>
              <tbody>
                {calibrationPoints.map((pt) => (
                  <tr
                    key={pt.mean_predicted_prob}
                    className={pt.unreliable ? "unreliable-row" : undefined}
                  >
                    <td>{fmt(pt.mean_predicted_prob, 3)}</td>
                    <td>{fmt(pt.fraction_of_positives, 3)}</td>
                    <td>
                      {pt.count !== null ? pt.count.toLocaleString() : "—"}
                    </td>
                    <td>
                      {pt.count === null ? (
                        "—"
                      ) : pt.unreliable ? (
                        <span className="pill-warn">Unreliable (n &lt; 30)</span>
                      ) : (
                        <span className="pill-ok">OK</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {isLinearModel ? (
        <div className="chart-grid">
          <div className="card chart-card">
            <h3>Numeric Feature Weight (Standardized |coef_|)</h3>
            <p className="chart-caption">
              <code>StandardScaler</code> applies only to numeric features — bar
              length is <strong>|coef_| per 1 SD</strong> change. Not directly
              comparable on the same scale as binary one-hot indicators. (
              {numericFeatures.length} in top 20.)
            </p>
            <div
              className="chart-container"
              style={{ height: Math.max(160, numericFeatures.length * 46) }}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={numericFeatures}
                  layout="vertical"
                  margin={{ left: 175, right: 20 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" fontSize={11} />
                  <YAxis
                    dataKey="label"
                    type="category"
                    width={170}
                    fontSize={11}
                  />
                  <Tooltip />
                  <Bar
                    dataKey="importance"
                    name="|coef_| (per 1 SD)"
                    fill="#0f766e"
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card chart-card">
            <h3>Categorical Feature Weights (Unscaled One-Hot |coef_|)</h3>
            <p className="chart-caption">
              One-hot <code>0/1</code> indicators are{" "}
              <strong>not standardized</strong> — bar length is{" "}
              <strong>|coef_| per 0→1 indicator flip</strong>, not directional
              or causal. ({categoricalFeatures.length} in top 20.)
            </p>
            <div
              className="chart-container"
              style={{ height: Math.max(260, categoricalFeatures.length * 24) }}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={categoricalFeatures}
                  layout="vertical"
                  margin={{ left: 210, right: 20 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" fontSize={11} />
                  <YAxis
                    dataKey="label"
                    type="category"
                    width={205}
                    fontSize={11}
                  />
                  <Tooltip />
                  <Bar
                    dataKey="importance"
                    name="|coef_| (0→1 flip)"
                    fill="#2563eb"
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      ) : (
        <div className="card chart-card" style={{ marginBottom: 20 }}>
          <h3>Top 20 Feature Importance</h3>
          <p className="chart-caption">
            Bars show model feature importance scores.
          </p>
          <div className="chart-container" style={{ height: 480 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={featureImportanceRows}
                layout="vertical"
                margin={{ left: 210, right: 20 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" fontSize={11} />
                <YAxis
                  dataKey="label"
                  type="category"
                  width={205}
                  fontSize={11}
                />
                <Tooltip />
                <Bar dataKey="importance" name="Importance" fill="#2563eb" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="card">
        <h3>Key Caveats &amp; Honest Limitations</h3>
        <ul className="caveat-list">
          <li>
            <strong>State features act as geographic proxies:</strong> State
            one-hot indicators dominate the top coefficient magnitudes, acting
            as proxies for distance, regional carrier coverage, and — in MA — a
            single seller (389 orders).
          </li>
          <li>
            The validation-to-test drop is hypothesized to stem from unobserved
            temporal disruptions (carrier delays, weather, holidays) not present
            at purchase time; this hypothesis is untested without carrier logs.
          </li>
          <li>
            The decision threshold ({fmt(evaluation.selected_threshold, 5)}) was
            tuned on the validation split (
            {(evaluation.splits.validation.positive_rate * 100).toFixed(2)}%
            base rate) and transfers poorly to the test split (
            {(evaluation.splits.test.positive_rate * 100).toFixed(2)}% base
            rate).
          </li>
          <li>
            Test Brier score ({fmt(testMetrics.brier_score)}) vs. naive
            constant-zero baseline ({fmt(testNaive.brier_score)}): check
            calibration closely when base rates shift between splits.
          </li>
          <li>
            Exact SHA-256 reproducibility of <code>evaluation.json</code> was
            verified only on the original Windows / Python 3.15.3 laptop
            environment.
          </li>
        </ul>
      </div>
    </div>
  );
}
