import type {
  AnalyticsQueryResponse,
  HealthResponse,
  ModelEvaluationPayload,
  PredictionRequest,
  PredictionResponse,
} from "../types/api";

const DEFAULT_API_BASE = "http://localhost:8000";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (typeof configured === "string" && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, "");
  }
  return DEFAULT_API_BASE;
}

export interface ValidationIssue {
  loc?: (string | number)[];
  msg: string;
  type?: string;
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly detail: string;
  public readonly validationIssues: ValidationIssue[];

  constructor(
    status: number,
    detail: string,
    validationIssues: ValidationIssue[] = [],
  ) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.validationIssues = validationIssues;
  }
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let detail = `Request failed with status ${response.status}`;
  let issues: ValidationIssue[] = [];

  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      detail = body.detail;
    } else if (Array.isArray(body.detail)) {
      issues = body.detail as ValidationIssue[];
      detail = issues
        .map((item) => {
          const cleanedMsg = item.msg.replace(/^Value error,\s*/i, "");
          const field = item.loc?.slice(1).join(".") ?? "";
          return field ? `${field}: ${cleanedMsg}` : cleanedMsg;
        })
        .join("; ");
    }
  } catch {
    // Non-JSON error body; keep generic message.
  }

  return new ApiError(response.status, detail, issues);
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export function fetchAnalytics<T = Record<string, unknown>>(
  slug: string,
): Promise<AnalyticsQueryResponse<T>> {
  return requestJson<AnalyticsQueryResponse<T>>(`/analytics/${slug}`);
}

export function fetchModelEvaluation(): Promise<ModelEvaluationPayload> {
  return requestJson<ModelEvaluationPayload>("/model/evaluation");
}

export function submitPrediction(
  payload: PredictionRequest,
): Promise<PredictionResponse> {
  return requestJson<PredictionResponse>("/predict", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
