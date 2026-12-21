# Customer Intelligence Platform: End-to-End Build Guide

> Give this file to your AI coding agent (Antigravity or similar) as the project brief, or keep it in the repo root as `PROJECT_BRIEF.md`. The agent builds phase by phase and stops for your approval after each one.

---

## 1. Role and goal

You are a senior engineer helping me build a portfolio project on my local machine. It must show three skill sets at once:

- **Software engineering:** APIs, database design, Docker, tests, CI.
- **AI/ML engineering:** feature engineering, model training, evaluation, serving.
- **Data analysis:** SQL, business metrics, dashboards.

**Project:** an end-to-end pipeline on the public **Olist Brazilian E-Commerce** dataset (Kaggle, about 100k orders, 9 CSV files).

1. Ingest raw CSVs into PostgreSQL with validation.
2. Answer concrete business questions with SQL.
3. Train and evaluate a model that predicts **late delivery**.
4. Serve predictions through a FastAPI service.
5. Show analytics and model output in a Streamlit dashboard.
6. Package with Docker Compose, tests and GitHub Actions CI.

---

## 2. Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.11+ |
| Database | PostgreSQL 16 |
| Data / ML | pandas, scikit-learn, XGBoost or LightGBM |
| API | FastAPI, Pydantic, Uvicorn |
| Dashboard | Streamlit, Plotly |
| Packaging | Docker, Docker Compose |
| Quality | pytest, ruff, pre-commit |
| CI | GitHub Actions |

Do not add other major dependencies without asking me first.

---

## 3. Working agreement (strict)

1. **One phase at a time.** Before each phase, state its scope, the files you will create or change, and its acceptance criteria. After the phase, run the build and tests, show the exact commands and output, then **STOP** and wait for my approval.
2. **Inspect before editing.** Read the current repo state first. Make the smallest coherent change that meets the phase scope.
3. **Tests for every phase.** No phase is done without passing tests.
4. **Never fabricate numbers.** Every metric, row count, latency or finding in the README or docs must come from code you actually ran. If something was not measured, write "not measured" or "planned".
5. **No secrets or data in git.** Use `.env` (commit only `.env.example`). Keep `data/raw/` and model binaries out of git.
6. **Tell me when you're blocked.** If a step needs something you can't do (for example, a Kaggle download needs my login), say exactly what I must do instead of working around it.
7. **Explain key decisions** in `docs/decisions.md` (why this split, why this metric, why this schema). I must be able to defend every choice in an interview.

---

## 4. Repository layout

```
customer-intelligence-platform/
├── data/
│   └── raw/                  # gitignored; Olist CSVs go here
├── db/
│   └── schema.sql
├── src/
│   ├── ingestion/            # load.py, validate.py
│   ├── ml/                   # features.py, train.py, evaluate.py, predict.py
│   ├── api/                  # main.py, schemas.py, model_loader.py
│   ├── dashboard/            # app.py
│   └── common/               # config.py, db.py, logging.py
├── sql/
│   └── analysis/             # 01_*.sql ... 10_*.sql
├── models/                   # gitignored; versioned model artifacts + metadata
├── tests/
│   ├── test_ingestion.py
│   ├── test_sql_analysis.py
│   ├── test_features.py
│   ├── test_training.py
│   └── test_api.py
├── docs/
│   ├── architecture.md
│   ├── decisions.md
│   ├── analysis.md
│   ├── model_card.md
│   └── images/               # dashboard screenshots
├── .github/workflows/ci.yml
├── docker-compose.yml
├── Dockerfile.api
├── Dockerfile.dashboard
├── Makefile
├── pyproject.toml
├── .env.example
├── .gitignore
└── README.md
```

---

## 5. Prerequisites (me, not the agent)

- Install: Python 3.11+, Docker Desktop, Git, and optionally `psql`.
- Download the dataset from Kaggle ("Brazilian E-Commerce Public Dataset by Olist") and place the CSVs in `data/raw/`:
  `olist_orders_dataset.csv`, `olist_order_items_dataset.csv`, `olist_customers_dataset.csv`, `olist_sellers_dataset.csv`, `olist_products_dataset.csv`, `olist_order_payments_dataset.csv`, `olist_order_reviews_dataset.csv`, `olist_geolocation_dataset.csv`, `product_category_name_translation.csv`.
- Create a GitHub repo and enable Actions.

---

## 6. Phases

### Phase 0: Foundation

**Scope:** repo skeleton, tooling, minimal CI.

- Create the layout above with empty packages and `__init__.py` files.
- `pyproject.toml` with dependencies and the ruff and pytest configuration.
- `Makefile` targets: `setup`, `lint`, `test`, `db-up`, `ingest`, `train`, `api`, `dashboard`, `up`, `down`.
- `.gitignore` (data, models, `.env`, `__pycache__`, `.venv`), `.env.example` (DB host, port, user, password, name, model path).
- `ci.yml`: install, `ruff check`, `pytest`.

**Acceptance:** `make lint` and `make test` pass on the skeleton, and CI is green on the first push.

### Phase 1: Database and ingestion

**Scope:** schema design, idempotent loading, data-quality checks.

- `db/schema.sql`: normalized tables for `customers`, `sellers`, `products`, `product_category_translation`, `orders`, `order_items`, `order_payments`, `order_reviews`, `geolocation`. Include primary keys, foreign keys, NOT NULL and CHECK constraints, and indexes on the columns used in joins and date filters.
- `src/ingestion/load.py`: loads the CSVs with explicit dtypes and date parsing. It must be **idempotent**: running it twice yields identical row counts (use truncate-and-reload or upserts, and document the choice).
- `src/ingestion/validate.py`: checks for nulls in key columns, duplicate keys, referential integrity, impossible dates (for example, delivered before purchased), and negative prices. Rejected rows are written to a `rejects` log with the reason.
- Document known data quirks (duplicate review IDs, missing delivery dates for undelivered orders) in `docs/decisions.md`.

**Acceptance:**
- `make db-up && make ingest` populates all tables.
- Running ingest twice gives the same counts.
- Tests cover each validation rule using small fixtures.
- Report the actual row count per table.

### Phase 2: SQL analysis

**Scope:** 8 to 10 numbered `.sql` files, each answering one business question, with a header comment stating the question.

Suggested questions:

1. Monthly revenue, order count and month-over-month growth.
2. Average order value and items per order over time.
3. Late-delivery rate (actual vs estimated delivery date) by month.
4. Late-delivery rate by seller state and by the 10 worst sellers (minimum order volume filter).
5. Effect of late delivery on review score.
6. Top product categories by revenue and by freight-cost share of price.
7. Customer repeat-purchase rate (use `customer_unique_id`, not `customer_id`).
8. Monthly cohort retention table.
9. Payment method mix and average installments.
10. Delivery time distribution (p50, p90) by customer state.

Use CTEs and window functions where they help clarity. Write `docs/analysis.md` with the real findings for each query.

**Acceptance:** all queries run without error. Tests check that each file executes and returns the expected columns. Findings in `docs/analysis.md` come only from real output.

### Phase 3: Machine learning

**Target:** `is_late = delivered_customer_date > estimated_delivery_date` for delivered orders.

**Rules:**
- Use only features **known at purchase time**: price, freight value, number of items, product weight and dimensions, category, seller state, customer state, seller-to-customer distance, purchase month/day-of-week/hour, payment type, installments, estimated delivery days.
- **No leakage:** no delivery timestamps, review data or anything that happens after purchase.
- Split by **time** (for example, oldest 70% train, next 15% validation, newest 15% test). Tune only on validation. Touch the test set once at the end.
- Handle class imbalance deliberately (class weights or threshold tuning) and document the choice.

**Deliverables:**
- `src/ml/features.py`: reproducible feature pipeline.
- `src/ml/train.py`: trains a baseline (logistic regression) and a stronger model (XGBoost/LightGBM), with a fixed random seed.
- `src/ml/evaluate.py`: ROC-AUC, PR-AUC, precision, recall, F1 at the chosen threshold, confusion matrix, calibration curve, and feature importance. Compare against a naive baseline (always predict "on time").
- Save the model plus a `metadata.json` (version, training date, data date ranges, metrics, feature list) in `models/`.
- `docs/model_card.md`: data, intended use, features, metrics, limitations, failure cases and fairness caveats.

**Acceptance:** `make train` reproduces the same metrics on a rerun. Tests cover the feature pipeline (no leakage columns, no NaN surprises) and a smoke test of training on a tiny sample.

### Phase 4: API

**Scope:** FastAPI service wrapping the model.

- `POST /predict`: validated Pydantic input; returns `prediction`, `probability`, `threshold` and `model_version`.
- `GET /health`: reports service and model-loaded status.
- `GET /stats`: request count and latency summary (p50, p95) since startup.
- Clean error handling for invalid input (422), missing model (503) and unexpected errors (500, no stack trace leaked).
- Structured logging of each request (no sensitive data).

**Acceptance:** pytest API tests cover success, validation errors, missing-model behavior and the health endpoint.

### Phase 5: Dashboard

**Scope:** Streamlit app reading from PostgreSQL.

- **Business tab:** revenue trend, late-delivery rate, seller and state breakdowns, retention (from Phase 2 queries).
- **Model tab:** metrics, confusion matrix, calibration curve, feature importance (from saved evaluation artifacts).
- **Predict tab:** a form that calls the API and shows the prediction and probability.
- Use caching so the dashboard isn't re-querying on every interaction.

**Acceptance:** runs with one command (`make dashboard`). Save screenshots to `docs/images/`.

### Phase 6: Packaging and release

**Scope:** Docker, CI and documentation.

- `docker-compose.yml`: Postgres (with a volume and healthcheck), an ingestion job, the API and the dashboard. `make up` brings it all up.
- Finish CI: lint, tests, and a Docker build.
- **README.md** with: problem statement, architecture diagram (Mermaid), prerequisites, setup and run steps, how to reproduce the results, a **measured results table** (model metrics, API latency, row counts), key design decisions, and honest limitations.
- `docs/architecture.md` describing components and data flow.

**Acceptance:** a fresh clone following only the README gets a working system. CI is green.

### Phase 7 (optional, only if everything above is done): GenAI layer

A natural-language question-to-SQL feature in the dashboard. Requirements:
- A read-only database role, SQL validated to `SELECT` only, a query timeout, and a row limit.
- An evaluation set of at least 20 questions with known correct SQL. Report the real execution-accuracy rate.
- Document failure cases honestly.

---

## 7. Definition of done

- [ ] All phases pass their acceptance criteria and tests.
- [ ] CI is green on the main branch.
- [ ] `make up` runs the full stack from a fresh clone.
- [ ] Every number in the README is reproducible from code.
- [ ] `docs/decisions.md` explains the major choices.
- [ ] Limitations are stated honestly.

---

## 8. Start now

Begin with **Phase 0 only**. First tell me your plan for Phase 0 and anything you need from me, then wait for my approval.

---

## Appendix: Resume bullets (fill with your own measured numbers)

- Built an end-to-end pipeline ingesting [N] e-commerce records into PostgreSQL with automated validation and [N] tests, runnable via Docker Compose.
- Trained a late-delivery classifier reaching [X] ROC-AUC on a time-based holdout set, leakage-checked and calibrated; served it through FastAPI with [N] ms p95 latency.
- Wrote [N] SQL analyses (cohort retention, seller performance) surfacing [specific finding], presented in a Streamlit dashboard.
- Set up GitHub Actions CI (lint, tests, Docker build) and containerized deployment of API, database and dashboard.

## Appendix: Interview questions to prepare

- Why a time-based split instead of a random split?
- What features did you exclude to avoid leakage, and why?
- Why this metric (PR-AUC vs ROC-AUC) for an imbalanced target?
- How is your ingestion idempotent?
- What would you change to run this at 100x the data?
- What does your model get wrong, and for which kinds of orders?
