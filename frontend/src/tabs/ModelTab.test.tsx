import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { clearQueryCache } from "../hooks/useCachedQuery";
import { ModelTab } from "./ModelTab";

const BASE_METRICS = {
  threshold: 0.17185,
  n_samples: 14470,
  positive_rate: 0.053421,
  predicted_positive_rate: 0.107395,
  accuracy: 0.8804,
  roc_auc: 0.7744,
  pr_auc: 0.1692,
  brier_score: 0.0488,
  precision: 0.1918,
  recall: 0.3855,
  f1: 0.2561,
  precision_at_50_recall: {
    target_recall: 0.5,
    achieved_recall: 0.5006,
    precision: 0.1561,
    threshold: 0.1345,
  },
  confusion_matrix: { tn: 10733, fp: 2781, fn: 653, tp: 304 },
  calibration_curve: {
    mean_predicted_prob: [0.06, 0.24],
    fraction_of_positives: [0.03, 0.18],
    bin_counts: [10500, 12],
  },
};

describe("ModelTab", () => {
  beforeEach(() => {
    clearQueryCache();
    vi.restoreAllMocks();
  });

  it("renders metrics, ablation, confusion matrix, and caveats from /model/evaluation", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          evaluation: {
            model_version: "v9.9.9",
            random_state: 42,
            selection_metric: "validation_pr_auc",
            selected_model: "logreg_unweighted",
            selected_threshold: 0.17185,
            splits: {
              train: {
                n_rows: 67529,
                positive_count: 6096,
                positive_rate: 0.090272,
                start_date: "2016-09-15 12:00:00",
                end_date: "2018-04-15 20:00:00",
              },
              validation: {
                n_rows: 14470,
                positive_count: 773,
                positive_rate: 0.053421,
                start_date: "2018-04-15 20:17:00",
                end_date: "2018-06-21 08:29:00",
              },
              test: {
                n_rows: 14471,
                positive_count: 957,
                positive_rate: 0.066132,
                start_date: "2018-06-21 08:41:00",
                end_date: "2018-08-29 15:00:00",
              },
            },
            validation_with_estimated_delivery_days: {
              logreg_unweighted: BASE_METRICS,
            },
            validation_without_estimated_delivery_days: {
              logreg_unweighted: { ...BASE_METRICS, roc_auc: 0.6396, pr_auc: 0.0888 },
            },
            test_final_selected_model: { ...BASE_METRICS, roc_auc: 0.6686, pr_auc: 0.1192 },
            test_naive_baseline: { ...BASE_METRICS, roc_auc: 0.5, pr_auc: 0.0661, f1: 0 },
            feature_importance_top_20: [
              { feature: "num__estimated_delivery_days", importance: 0.7489 },
            ],
          },
          metadata: {
            model_version: "v9.9.9",
            trained_at: "2026-12-21T12:00:00Z",
            selected_model: "logreg_unweighted",
            selected_threshold: 0.17185,
            feature_columns: [],
            excluded_leakage_columns: [],
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<ModelTab />);

    await waitFor(() => {
      expect(screen.getByText(/Version v9\.9\.9/)).toBeInTheDocument();
    });

    expect(screen.getAllByText("0.6686").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("0.1192").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("0.0888")).toBeInTheDocument();
    expect(screen.getByText("10,733")).toBeInTheDocument();
    expect(screen.getByText("10,500")).toBeInTheDocument();
    expect(screen.getByText(/Unreliable \(n < 30\)/)).toBeInTheDocument();
    expect(
      screen.getByText(/Numeric Feature Weight \(Standardized \|coef_\|\)/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Categorical Feature Weights \(Unscaled One-Hot \|coef_\|\)/),
    ).toBeInTheDocument();
    expect(screen.getByText(/geographic proxies/i)).toBeInTheDocument();
    expect(screen.getByText(/hypothesized/i)).toBeInTheDocument();
  });

  it("shows an error banner when /model/evaluation returns 503", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ detail: "Model evaluation artifacts are unavailable" }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<ModelTab />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Model evaluation artifacts are unavailable",
      );
    });
  });
});
