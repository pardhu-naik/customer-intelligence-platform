# Customer Intelligence Platform

An end-to-end e-commerce data engineering, analytics, machine learning, API, and dashboard project built on the public **Olist Brazilian E-Commerce** dataset (9 CSV files).

> **Project status:** Phases 0–3 (Foundation, Database & Ingestion, SQL Analysis, ML Late-Delivery Model) complete. Phases 4–6 (FastAPI service, Streamlit dashboard, full Docker Compose stack) are planned and not yet implemented.

---

## Project Brief

See [Customer_Intelligence_Platform_Build.md](Customer_Intelligence_Platform_Build.md) for the full phase-by-phase specification and [docs/decisions.md](docs/decisions.md) for architecture and design rationale.

---

## Prerequisites

- **Python 3.11+** (on `PATH`)
- **Git** (on `PATH`)
- **Docker Desktop** (required starting in Phase 1 for PostgreSQL and Phase 6 for full stack)
- **GNU `make`** (optional — PowerShell equivalents are listed below)
- **Olist dataset CSVs** placed in `data/raw/` (gitignored):
  - `olist_customers_dataset.csv`
  - `olist_geolocation_dataset.csv`
  - `olist_orders_dataset.csv`
  - `olist_order_items_dataset.csv`
  - `olist_order_payments_dataset.csv`
  - `olist_order_reviews_dataset.csv`
  - `olist_products_dataset.csv`
  - `olist_sellers_dataset.csv`
  - `product_category_name_translation.csv`

---

## Setup (Phase 0)

Create and activate a virtual environment, copy `.env.example` to `.env`, and install dev dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pre-commit install
```

Run lint and tests:

```powershell
ruff check .
ruff format --check .
pytest
```

---

## Command Reference (`make` Targets & PowerShell Equivalents)

| `make` target | PowerShell equivalent | Status |
|---|---|---|
| `make setup` | `python -m pip install --upgrade pip; python -m pip install -e ".[dev]"; pre-commit install` | Available (Phase 0) |
| `make lint` | `ruff check .; ruff format --check .` | Available (Phase 0) |
| `make test` | `pytest` | Available (Phase 0) |
| `make db-up` | `docker compose up -d db` | Available (Phase 1) |
| `make ingest` | `python -m src.ingestion.load` | Available (Phase 1) |
| `make train` | `python -m src.ml.train` | Available (Phase 3) |
| `make api` | `uvicorn src.api.main:app --reload` | Planned (Phase 4) |
| `make dashboard` | `streamlit run src/dashboard/app.py` | Planned (Phase 5) |
| `make up` | `docker compose up --build` | Planned (Phase 6) |
| `make down` | `docker compose down` | Planned (Phase 6) |

---

## Measured Results

| Metric | Value |
|---|---|
| Ingested PostgreSQL row counts | 1,550,922 total across 9 tables (0 rejects, 189 warnings; identical across 2 runs) |
| SQL analysis findings | 10 queries verified — 8.11% late rate (7,826 / 96,470 delivered); late orders score 2.567 vs. 4.294 stars; 3.04% repeat rate ([docs/analysis.md](docs/analysis.md)) |
| Late-delivery model ROC-AUC / PR-AUC | `logreg_unweighted` (`v1.0.0`) — Val: `0.7744` / `0.1692`; Test (once): `0.6686` / `0.1192` vs. naive `0.5000` / `0.0661` ([docs/model_card.md](docs/model_card.md)) |
| API latency (p50 / p95) | not measured (Phase 4) |

### Ingested PostgreSQL Row Counts (Phase 1)

| Table | Rows Loaded | Rejected | Warnings |
|---|---:|---:|---:|
| `product_category_translation` | 71 | 0 | 0 |
| `customers` | 99,441 | 0 | 0 |
| `sellers` | 3,095 | 0 | 0 |
| `products` | 32,951 | 0 | 0 |
| `orders` | 99,441 | 0 | 189 |
| `order_items` | 112,650 | 0 | 0 |
| `order_payments` | 103,886 | 0 | 0 |
| `order_reviews` | 99,224 | 0 | 0 |
| `geolocation` | 1,000,163 | 0 | 0 |
| **Total** | **1,550,922** | **0** | **189** |

Warnings breakdown (`data/processed/data_quality_warnings.csv`, gitignored): 166 `anomaly_date:carrier_before_purchase`, 23 `anomaly_date:delivered_before_carrier`. See [docs/decisions.md](docs/decisions.md) (`D-010`) for Option A handling.

---

## Repository Layout

```text
Customer_Intelligence_Platform/
├── data/raw/                   # gitignored; 9 Olist CSV files
├── db/schema.sql               # PostgreSQL 16 normalized schema (Phase 1)
├── src/
│   ├── common/                 # config, db, logging utilities
│   ├── ingestion/              # CSV loader and validator
│   ├── ml/                     # features, training, evaluation, prediction
│   ├── api/                    # FastAPI service
│   └── dashboard/              # Streamlit dashboard
├── sql/analysis/               # 10 verified SQL business queries (Phase 2)
├── models/                     # gitignored; trained model artifacts + metadata
├── tests/                      # pytest suite
├── docs/                       # decisions, analysis, model card, screenshots
├── .github/workflows/ci.yml    # GitHub Actions CI
├── .env.example                # environment variable template
├── .gitignore
├── .pre-commit-config.yaml     # ruff pre-commit hooks
├── Customer_Intelligence_Platform_Build.md
├── docker-compose.yml          # PostgreSQL 16 service (Phase 1)
├── Makefile
├── pyproject.toml
└── README.md
```
