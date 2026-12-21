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
