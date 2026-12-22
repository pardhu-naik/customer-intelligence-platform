# Architecture & Design Decisions

This document records the key engineering, data, and ML decisions made in this project along with their rationale and trade-offs, so every choice can be explained and defended clearly.

---

## Phase 0: Foundation

### D-001: Single-repo `src/` package layout
- **Decision:** Organize application code under `src/` with dedicated subpackages (`common`, `ingestion`, `ml`, `api`, `dashboard`), alongside top-level `db/`, `sql/analysis/`, `tests/`, `docs/`, `data/raw/`, and `models/`.
- **Why:** Separates concerns cleanly between data engineering, ML, serving, UI, and SQL analytics while keeping everything in one easy-to-navigate repository that installs cleanly with `pyproject.toml`.
- **Alternative considered:** Flat scripts in the repo root. Rejected because imports become brittle and code boundaries blur as the API, dashboard, and tests grow.

### D-002: `psycopg[binary]` (version 3) for PostgreSQL
- **Decision:** Use `psycopg[binary]>=3.1` as the PostgreSQL driver instead of `psycopg2-binary`.
- **Why:** `psycopg` v3 is the current, actively maintained PostgreSQL driver for Python with better type annotations, native connection pooling support, and improved `COPY` support (useful for bulk-loading the ~1M-row geolocation table in Phase 1).
- **Alternative considered:** `psycopg2-binary`. Still widely used, but in maintenance mode compared to v3.

### D-003: Staged dependency management
- **Decision:** Keep Phase 0 dependencies minimal (`psycopg[binary]` runtime, plus `pytest`, `ruff`, and `pre-commit` in the `dev` extra). Defer ML (`pandas`, `scikit-learn`, `xgboost`/`lightgbm`), API (`fastapi`, `uvicorn`, `pydantic`), and dashboard (`streamlit`, `plotly`) dependencies to their respective phases.
- **Why:** Avoids installing heavy unused libraries early, keeps CI fast in early phases, and ensures every dependency in `pyproject.toml` is actively exercised and justified when added.

### D-004: `ruff` + `pytest` + `pre-commit` + GitHub Actions CI
- **Decision:** Standardize on `ruff` for linting and formatting (rules `E`, `F`, `I`, `UP`, `B`, `SIM`, line length 100, target Python 3.11), `pytest` for testing, `.pre-commit-config.yaml` running `ruff`, and a GitHub Actions workflow running lint and tests on `main`.
- **Why:** `ruff` replaces several slower Python tools (flake8, isort, black) with one fast binary and consistent configuration inside `pyproject.toml`. Enforcing checks in CI catches broken code before merging.

### D-005: Keep `.gitignore` scoped to `data/raw/` and `models/`
- **Decision:** Ignore `data/raw/*`, `data/processed/*`, and `models/*` while keeping `.gitkeep` files tracked. Do **not** add a global `*.csv` rule.
- **Why:** Raw Olist CSVs (~126 MB total) and trained model binaries must stay out of git, while small synthetic CSV fixtures in `tests/` should remain committable in later phases.

### D-006: Retain `Makefile` and document PowerShell equivalents
- **Decision:** Keep `Makefile` with all brief-required targets (`setup`, `lint`, `test`, `db-up`, `ingest`, `train`, `api`, `dashboard`, `up`, `down`) and document PowerShell equivalents in `README.md`.
- **Why:** Linux/macOS/CI/WSL users get standard `make` ergonomics, while Windows developers without GNU `make` installed can run the exact same commands directly in PowerShell.

### D-007: Keep `Customer_Intelligence_Platform_Build.md` unchanged
- **Decision:** Leave the original build brief at `Customer_Intelligence_Platform_Build.md` rather than renaming it to `PROJECT_BRIEF.md`.
- **Why:** Avoids unnecessary churn and keeps all references to the brief consistent.

---

## Phase 1: Database and Ingestion

### D-008: Normalized PostgreSQL 16 schema with `TEXT` zip prefixes and naive `TIMESTAMP`
- **Decision:** Model the 9 Olist tables in `db/schema.sql` with explicit PKs, FKs, `NOT NULL`, `CHECK` constraints, and indexes on join keys and order date columns. Store zip code prefixes as `TEXT` (not `INTEGER`) and timestamps as `TIMESTAMP` without time zone.
- **Why:** Brazilian zip prefixes frequently start with `0` (e.g., `01037`), which integer storage silently strips. Source CSV timestamps carry no timezone offset, so storing naive `TIMESTAMP` avoids fabricating a timezone assumption (documentation notes they are Brazilian source timestamps).

### D-009: Real Olist data quirks handled explicitly in schema
- **Duplicate `review_id` (789 duplicated IDs, 0 duplicate `(review_id, order_id)` pairs):** Use composite primary key `(review_id, order_id)` on `order_reviews` instead of `review_id` alone.
- **Missing and untranslated product categories (610 NULL, 2 absent from translation CSV):** Keep `products.product_category_name` nullable without a hard FK to `product_category_translation` (`pc_gamer` and `portateis_cozinha_e_preparadores_de_alimentos` are absent from the translation file). Analytical queries use `LEFT JOIN`.
- **Source column typos:** Normalize `product_name_lenght` and `product_description_lenght` to `product_name_length` and `product_description_length` during ingestion.
- **Zero-value payments (9 rows with `payment_value = 0`):** Use `CHECK (payment_value >= 0)` rather than `> 0`.
- **Repeated geolocation zip prefixes (1,000,163 rows):** Use `geolocation_id BIGINT GENERATED ALWAYS AS IDENTITY` as a surrogate primary key and index `geolocation_zip_code_prefix`.
- **NULL delivery/approval timestamps (2,965 NULL `order_delivered_customer_date`, 160 NULL `order_approved_at`):** Keep these columns nullable because undelivered/canceled/in-progress orders legitimately lack delivery dates.

### D-010: Option A handling for order timestamp anomalies
- **Decision:** Hard-reject orders where `order_delivered_customer_date < order_purchase_timestamp` (enforced both in `validate.py` and by a PostgreSQL `CHECK` constraint). For `order_delivered_carrier_date < order_purchase_timestamp` (166 rows) and `order_delivered_customer_date < order_delivered_carrier_date` (23 rows), **keep the order** and record a non-blocking warning in `data/processed/data_quality_warnings.csv`.
- **Why:** Dropping those 189 orders would cascade-reject their dependent `order_items`, `order_payments`, and `order_reviews`, silently distorting revenue, order counts, and retention metrics in Phase 2. Logging them preserves full transparency and lets downstream queries filter them explicitly when computing carrier transit time.

### D-011: Idempotent single-transaction truncate-and-reload with `COPY`
- **Decision:** `src/ingestion/load.py` applies the schema, runs `TRUNCATE TABLE ... RESTART IDENTITY CASCADE`, and bulk-loads all 9 tables via `psycopg` v3 `COPY FROM STDIN` inside a single database transaction. `geolocation` (~1M rows) is streamed row by row.
- **Why:** Truncate-and-reload in one transaction guarantees exact idempotency (running ingestion twice yields identical row counts) and atomicity (any error rolls back rather than leaving partial data). `COPY` is far faster than row-by-row `INSERT`s for 1M+ rows.
- **Alternative considered:** Per-row `INSERT ... ON CONFLICT DO UPDATE`. Slower for bulk historical snapshots and more complex to maintain for composite keys and surrogate-keyed `geolocation`.

### D-012: Stdlib `csv` + `.env` loader (no extra Phase 1 dependencies)
- **Decision:** Use Python's built-in `csv`, `decimal`, `datetime`, and `dataclasses` modules together with the already-installed `psycopg[binary]` v3 driver, deferring `pandas` until Phase 3.
- **Why:** Keeps Phase 1 lightweight, avoids float-precision surprises on currency columns (`Decimal` → `NUMERIC(12, 2)`), and ensures explicit per-row error reporting for rejects and warnings.

---

## Phase 2: SQL Analysis

### D-013: SQL analytical metric definitions and filters
- **Primary revenue:** `SUM(order_items.price)` (merchandise GMV, excluding freight), with `freight_value` and `gross_revenue` (`SUM(price + freight_value)`) reported alongside it in Q1, Q2, and Q6 so freight-share analysis remains clean while still reporting total customer spend.
- **Order status filters:**
  - Exclude `canceled` and `unavailable` (`order_status NOT IN ('canceled', 'unavailable')`) for Q1 (revenue/growth), Q2 (AOV/items), Q6 (categories), Q7 (repeat purchases), Q8 (cohorts), and Q9 (payments).
  - Filter to delivered orders (`order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL`) for Q3 (monthly late rate), Q4 (worst sellers vs. state), Q5 (review score impact), and Q10 (delivery time distribution).
- **Late-delivery definition:** `order_delivered_customer_date > order_estimated_delivery_date`, kept identical to the Phase 3 ML target so analytics and modeling measure the same outcome.
- **Seller volume threshold (Q4):** Minimum `30` delivered `(order_id, seller_id)` pairs to prevent one-order sellers from dominating the worst-seller list. Kept as a single query returning the 10 worst sellers alongside their state's overall late rate; sensitivity at `20` and `50` orders is recorded in `docs/analysis.md`.
- **Anti-fan-out aggregation:** `order_items` and `order_reviews` are aggregated to `order_id` before joining to `orders`, and Q4 deduplicates to `(order_id, seller_id)`, so multi-item and multi-review orders are never double-counted.
- **Category translation handling (Q6):** `LEFT JOIN product_category_translation` with `COALESCE(english, original, 'uncategorized')` preserves products with NULL or untranslated categories.
- **Customer identity (Q7, Q8):** Always group by `customers.customer_unique_id`, never `customer_id`, because Olist generates a new `customer_id` per order.

### D-014: Pure `.env` parsing without mutating `os.environ`
- **Decision:** Changed `_load_dotenv()` in `src/common/config.py` to return a local `dict[str, str]` instead of writing keys into process-wide `os.environ`.
- **Why:** During Phase 2 testing, `tests/test_ingestion.py::test_config_loads_dotenv_without_overriding` loaded a synthetic `.env` with `DB_PORT=5555`, which leaked into `tests/test_sql_analysis.py` and caused all 10 live PostgreSQL queries to fail with `Connection refused` on port `5555`. Keeping configuration loading side-effect-free prevents cross-test and cross-component contamination.

---

## Phase 3: Machine Learning

### D-015: Purchase-time features, chronological split, and model selection
- **Target:** `is_late = (order_delivered_customer_date > order_estimated_delivery_date)` for delivered orders (`96,470` rows, `8.11%` late), identical to Phase 2 SQL definitions.
- **No-leakage allowlist & blocklist:** `src/ml/features.py` restricts features to 22 attributes known at purchase time and explicitly blocks delivery timestamps, `order_approved_at`, `shipping_limit_date`, `order_status`, and all review columns (enforced by `assert_no_leakage()` and `tests/test_features.py`).
- **Chronological 70 / 15 / 15 split:** Sorted by `(order_purchase_timestamp, order_id)`. Captures realistic temporal shift (`9.03%` train → `5.34%` val → `6.61%` test) instead of inflating metrics with a random split.
- **Model comparison & selection:** Compared naive always-on-time, unweighted/balanced Logistic Regression, and unweighted/weighted XGBoost (`scale_pos_weight = n_neg / n_pos` on train only) strictly on **validation PR-AUC**, tuning the decision threshold on validation to maximize F1. Unweighted Logistic Regression (`logreg_unweighted`) won on validation (`PR-AUC 0.1692`, `ROC-AUC 0.7744`, `Brier 0.0488`) and was evaluated **once** on the holdout test set (`PR-AUC 0.1192`, `ROC-AUC 0.6686`, `F1 0.1504`).
- **Why keep `estimated_delivery_days` visible via ablation:** Evaluated all 4 models on validation without `estimated_delivery_days` (`logreg_unweighted` PR-AUC dropped `0.1692` → `0.0888`) to verify honestly how much predictive signal comes from the promised delivery window vs. physical/geographic features.
- **Determinism:** Fixed `random_state=42`, single-threaded XGBoost (`n_jobs=1`), and excluded wall-clock timestamps from `models/evaluation.json` so repeated runs produce byte-for-byte identical JSON (`SHA-256: A0E330717CB80D2020AA285970E858BA8A561886B0E634EC34E3F0167DCA170C`).
- **Python 3.15 compatibility:** Verified binary wheels exist on PyPI for `pandas`, `numpy`, `scipy`, `scikit-learn`, and `xgboost` on Python 3.15.3 before installing; no Python downgrade was needed.

---

## Phase 4: FastAPI Service

### D-016: Strict API contracts, liveness vs. readiness, and security assumptions
- **Separate `/live` and `/health` probes:** `GET /live` always returns HTTP `200` (`{"status": "alive"}`) while the process is running. `GET /health` acts as a readiness check — HTTP `200` when the model is loaded, HTTP `503` with `{"status": "degraded", "model_loaded": false, "model_version": null}` when artifacts are missing.
- **Strict Pydantic v2 input validation:** `PredictionRequest` uses `extra="forbid"` to block unknown/leakage fields, uppercases and validates `customer_state` / `seller_state` against the 27 Brazilian UF codes, restricts `primary_category` to `^[a-z0-9_]+$` (1–100 chars), restricts `primary_payment_type` to known categories, and checks cross-field bounds (`num_distinct_products <= num_items`, `num_sellers <= num_items`, `max_weight_g <= total_weight_g`).
- **Server-side derived features:** `freight_ratio` and `same_state` are computed inside `PredictionRequest.to_feature_dict()` rather than accepted from clients, preventing contradictory input payloads.
- **Startup feature-contract check:** If model artifacts exist, startup compares `metadata.json`'s `feature_columns` against `EXPECTED_API_FEATURES` and fails fast with `ValueError` on any mismatch rather than silently serving misaligned inputs.
- **Bounded stats & safe logging:** Request latency stats (`p50`, `p95`) are stored in a thread-safe `collections.deque(maxlen=10_000)` to bound memory. Middleware logs only HTTP method, path, status code, and duration (no request bodies or sensitive data). Unhandled exceptions return HTTP `500` with a generic JSON message and no stack trace.
- **`joblib` trust assumption:** Model artifacts are deserialized with `joblib` (pickle-based), which can execute arbitrary code if tampered with. Only trusted artifacts produced by this repository's training pipeline may be loaded.
- **Out-of-scope production hardening:** This local portfolio API has **no authentication, no rate limiting, and no HTTPS/TLS termination**. Production deployment should place it behind an API gateway or reverse proxy providing TLS, auth, and throttling.

### D-017: Phase 4 analytics endpoints, CORS allowlist, separated error stats, and React Phase 5
- **Frontend pivot (Phase 5):** Phase 5 will be built as a **React** frontend instead of Streamlit. The FastAPI service therefore exposes JSON analytics endpoints and CORS headers directly so the browser app talks to one backend API.
- **Allowlisted SQL analytics endpoints:** `GET /analytics` lists all 10 Phase 2 queries, and `GET /analytics/{slug}` executes only pre-registered `.sql` files from `sql/analysis/` (no arbitrary SQL, no path traversal). PostgreSQL values (`Decimal`, `date`, `datetime`) are serialized to JSON-safe scalars; unknown slugs return `404`, and database errors return `503` without leaking credentials or stack traces.
- **Explicit CORS allowlist:** Configured via `CORS_ORIGINS` env var (defaulting to local React dev origins `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`) — never `*`.
- **Separated error counts in `/stats`:** `client_error_count` (`4xx`, including `validation_error_count` for `422` and `404` unknown slugs) is tracked separately from `server_error_count` (`5xx`, including `503` unavailable and `500` unexpected errors) so bad client payloads are never confused with backend outages.

---

## Phase 5: React Frontend Dashboard

### D-018: React + TypeScript + Vite dashboard, live evaluation endpoint, and Phase 5b split
- **Stack:** React 19, TypeScript, Vite, Recharts, Vitest, and React Testing Library under `frontend/`. `package-lock.json` is committed for reproducible installs.
- **Scoped Business tab (Phase 5 vs. Phase 5b):** Phase 5 delivers the KPI strip (showing both late-delivery denominators: all delivered orders vs. reviewed delivered orders) plus the 5 core visualizations (monthly revenue & gross spend, monthly late-delivery rate, review score impact, top 10 categories & freight share, delivery time `p50`/`p90` by state). Worst sellers, AOV & items trend, cohort retention heatmap, and payment method mix are deferred to **Phase 5b**.
- **No hardcoded ML metrics:** Added `GET /model/evaluation` (`200` when present, `503` when missing) so the Model tab renders directly from the saved Phase 3 artifacts (`evaluation.json` and `metadata.json`).
- **In-memory caching:** `useCachedQuery` caches API responses per key so switching tabs does not re-query uncached PostgreSQL endpoints; users can trigger a live reload with the Refresh button.

### D-019: Phase 3b recorded as negative result — no model promotion
- **Decision:** Keep `v1.0.0` (`baseline_logreg_unweighted`, 22 purchase-time features) as the active serving model. Do **not** promote any Phase 3b model.
- **Why:** Even with strictly causal, leakage-tested historical seller/route/slack and holiday features (verified via 6 proof tests in `tests/test_phase3b_features.py`), the best Phase 3b model (`p3b_train_only_xgboost_unweighted`) did not beat `v1.0.0` on validation PR-AUC (`0.1665` vs. `0.1692`; 1,000-resample bootstrap 95% CI for diff: `[-0.0158, +0.0109]`), and Logistic Regression degraded (`0.1692` → `0.1466`).
- **XGBoost gain characterization:** The `+0.0168` PR-AUC gain over baseline XGBoost (`0.1497` → `0.1665`) is **small and uncertain** (95% CI `[+0.0014, +0.0321]`).
- **Cost-threshold honesty:** Under the **assumed** `1:5` (`FP:FN`) cost ratio, the validation cost-optimal threshold (`0.244764`) cost **more** on holdout test than naive always-on-time (`5,169` vs. `4,785`). Break-even is `FP / TP = 1,264 / 176 ≈ 7.18×`. No further test-set evaluations were run for model selection.

---

## Phase 6: Packaging, CI & Release

### D-020: Docker Compose topology, Nginx reverse proxy, and CI Postgres/Node matrix
- **4-service Compose stack:** `db` (`postgres:16`), `loader` (one-shot ingestion job), `api` (`Dockerfile.api`, non-root `appuser`), and `frontend` (`Dockerfile.dashboard`, multi-stage `node:22-alpine` → `nginx:1.27-alpine`). Keeps `Dockerfile.dashboard` to match the brief's repository layout.
- **Nginx `/api/` proxy:** Inside Compose, the React bundle is built with `VITE_API_BASE_URL=/api`, and Nginx proxies `/api/` to `http://api:8000/`. This avoids hardcoded localhost URLs and same-origin CORS issues in containerized deployments while preserving `http://localhost:8000` for local Vite dev.
- **Read-only mounted artifacts:** `models/` and `sql/analysis/` are mounted read-only into `api` rather than baked into images. Fresh clones without `models/` start degraded (`/live` → `200`, `/health` and `/predict` → `503`).
- **`api` depends on `db` healthy (not `loader`):** Prevents a missing `data/raw/` CSV directory on a fresh clone from blocking the entire stack from starting.
- **Python version strategy:** Local development ran on **Python 3.15.3** (Windows). Docker pins **`python:3.11-slim`** for broad Linux wheel stability, and CI tests a **`["3.11", "3.13"]`** matrix (matching `requires-python = ">=3.11"`).
- **Synthetic CI Postgres fixture (`tests/seed_ci_db.py`):** Raw Olist CSVs are gitignored, so CI seeds 35 synthetic delivered orders (covering Q4's `HAVING COUNT(*) >= 30` filter, repeat `customer_unique_id`, late/on-time reviews, and NULL categories) into a `postgres:16` service container so all live-DB tests execute instead of skipping.
