import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PredictTab } from "./PredictTab";

describe("PredictTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("submits valid inputs and renders prediction output", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          prediction: 1,
          probability: 0.196376,
          threshold: 0.17185,
          model_version: "v1.0.0",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<PredictTab />);
    fireEvent.click(
      screen.getByRole("button", { name: /Predict Late-Delivery Risk/i }),
    );

    await waitFor(() => {
      expect(screen.getByRole("region", { name: "Prediction Result" })).toBeInTheDocument();
    });

    expect(screen.getByText(/Elevated Late-Delivery Risk/)).toBeInTheDocument();
    expect(screen.getByText("19.64%")).toBeInTheDocument();
    expect(screen.getByText("17.185%")).toBeInTheDocument();
    expect(screen.getByText(/Model v1\.0\.0/)).toBeInTheDocument();
  });

  it("validates primary_category pattern client-side", () => {
    render(<PredictTab />);
    const input = screen.getByLabelText("Primary Category");
    fireEvent.change(input, { target: { value: "Bad Category!" } });

    expect(
      screen.getByText(/lowercase letters, digits, or underscores/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Predict Late-Delivery Risk/i }),
    ).toBeDisabled();
  });

  it("surfaces 422 validation error details cleanly without Value error prefix", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: [
            {
              loc: ["body"],
              msg: "Value error, num_distinct_products cannot exceed num_items",
            },
          ],
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<PredictTab />);
    fireEvent.click(
      screen.getByRole("button", { name: /Predict Late-Delivery Risk/i }),
    );

    await waitFor(() => {
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent(
        "HTTP 422: num_distinct_products cannot exceed num_items",
      );
      expect(alert).not.toHaveTextContent(/Value error/i);
    });
  });

  it("surfaces 503 degraded API error cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Model is not loaded" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<PredictTab />);
    fireEvent.click(
      screen.getByRole("button", { name: /Predict Late-Delivery Risk/i }),
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "HTTP 503: Model is not loaded",
      );
    });
  });
});
