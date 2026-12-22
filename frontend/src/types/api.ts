export interface HealthResponse {
  status: "ok" | "degraded";
  model_loaded: boolean;
  model_version: string | null;
}

export interface AnalyticsQueryResponse<T = Record<string, unknown>> {
  slug: string;
  query_file: string;
  denominator_note: string | null;
  columns: string[];
  row_count: number;
  rows: T[];
}

export interface MonthlyRevenueRow {
  purchase_month: string;
  order_count: number;
  orders_with_items: number;
  revenue: number;
  freight_value: number;
  gross_revenue: number;
  prev_month_revenue: number | null;
  mom_revenue_growth_pct: number | null;
}

export interface MonthlyLateRow {
  purchase_month: string;
  delivered_orders: number;
  late_orders: number;
  late_rate_pct: number;
  avg_days_vs_estimate: number;
}

export interface ReviewScoreRow {
  delivery_status: "late" | "on_time";
  reviewed_orders: number;
  order_share_pct: number;
  avg_review_score: number;
  median_review_score: number;
  share_1_star_pct: number;
  share_5_star_pct: number;
}

export interface TopCategoryRow {
  category_name: string;
  order_count: number;
  items_sold: number;
  revenue: number;
  freight_value: number;
  gross_revenue: number;
  revenue_share_pct: number;
  freight_share_of_price_pct: number;
}

export interface RepeatPurchaseRow {
  total_unique_customers: number;
  single_order_customers: number;
  repeat_customers: number;
  repeat_customer_rate_pct: number;
  total_orders: number;
  orders_from_repeat_customers: number;
  repeat_order_share_pct: number;
  avg_orders_per_customer: number;
  max_orders_by_customer: number;
}

export interface DeliveryTimeStateRow {
  customer_state: string;
  delivered_orders: number;
  p50_delivery_days: number;
  p90_delivery_days: number;
  avg_delivery_days: number;
  late_rate_pct: number;
}

export interface SplitSummary {
  n_rows: number;
  positive_count: number;
  positive_rate: number;
  start_date: string;
  end_date: string;
}

export interface PrecisionAtRecall {
  target_recall: number;
  achieved_recall: number | null;
  precision: number | null;
  threshold: number | null;
}

export interface ModelMetrics {
  threshold: number;
  n_samples: number;
  positive_rate: number;
  predicted_positive_rate: number;
  accuracy: number;
  roc_auc: number;
  pr_auc: number;
  brier_score: number;
  precision: number;
  recall: number;
  f1: number;
  precision_at_50_recall: PrecisionAtRecall;
  confusion_matrix: {
    tn: number;
    fp: number;
    fn: number;
    tp: number;
  };
  calibration_curve: {
    mean_predicted_prob: number[];
    fraction_of_positives: number[];
    bin_counts?: number[];
  };
}

export interface FeatureImportanceItem {
  feature: string;
  importance: number;
}

export interface ModelEvaluationPayload {
  evaluation: {
    model_version: string;
    random_state: number;
    selection_metric: string;
    selected_model: string;
    selected_threshold: number;
    splits: {
      train: SplitSummary;
      validation: SplitSummary;
      test: SplitSummary;
    };
    validation_with_estimated_delivery_days: Record<string, ModelMetrics>;
    validation_without_estimated_delivery_days: Record<string, ModelMetrics>;
    test_final_selected_model: ModelMetrics;
    test_naive_baseline: ModelMetrics;
    feature_importance_top_20: FeatureImportanceItem[];
  };
  metadata: {
    model_version: string;
    trained_at: string;
    selected_model: string;
    selected_threshold: number;
    feature_columns: string[];
    excluded_leakage_columns: string[];
  };
}

export type PaymentType =
  | "credit_card"
  | "boleto"
  | "voucher"
  | "debit_card"
  | "unknown";

export interface PredictionRequest {
  total_price: number;
  total_freight: number;
  num_items: number;
  num_distinct_products: number;
  num_sellers: number;
  total_weight_g: number | null;
  max_weight_g: number | null;
  total_volume_cm3: number | null;
  avg_photos_qty: number | null;
  primary_category: string;
  customer_state: string;
  seller_state: string;
  seller_customer_distance_km: number | null;
  purchase_month: number;
  purchase_dayofweek: number;
  purchase_hour: number;
  estimated_delivery_days: number;
  primary_payment_type: PaymentType;
  max_installments: number | null;
  total_payment_value: number | null;
}

export interface PredictionResponse {
  prediction: 0 | 1;
  probability: number;
  threshold: number;
  model_version: string;
}

export const BRAZIL_STATES = [
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO",
  "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
  "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
] as const;

export const PAYMENT_TYPES: readonly PaymentType[] = [
  "credit_card",
  "boleto",
  "voucher",
  "debit_card",
  "unknown",
];
