# Customer Intelligence Platform

![CI](https://github.com/pardhu-naik/customer-intelligence-platform/actions/workflows/ci.yml/badge.svg)

An end-to-end e-commerce data engineering, analytics, machine learning, API, and React dashboard project built on the public **Olist Brazilian E-Commerce** dataset (`1,550,922` ingested rows across 9 tables).

> **Project status:** Phases 0–6 complete (`backend 3.11`, `backend 3.13`, and `docker` CI jobs green on GitHub; `frontend` checks green locally after `jsdom@31.3.0` upgrade). Phase 5b (extra Business tab charts) and Phase 7 (GenAI NL-to-SQL) are optional future extensions.

---

## Problem Statement

Late deliveries severely damage customer satisfaction on Olist: delivered orders arriving after their estimated date average **2.567 stars** (46.12% 1-star) compared with **4.294 stars** (6.55% 1-star) for on-time orders. This platform:

1. Validates and loads all 9 raw Olist CSVs idempotently into PostgreSQL 16.
2. Answers 10 concrete business questions with reusable SQL queries.
3. Trains and honestly evaluates a leakage-free late-delivery classifier on a chronological holdout set (plus a documented negative feature-engineering experiment, Phase 3b).
4. Serves predictions, analytics, model diagnostics, and runtime stats through a typed FastAPI service.
5. Visualizes KPIs, diagnostics, and live predictions in a React + TypeScript + Recharts dashboard.
6. Packages the full stack with Docker Compose, Nginx, and a 3-job GitHub Actions CI workflow.

---

## Architecture

See [docs/architecture.md](docs/architecture.md) for full component details and [docs/decisions.md](docs/decisions.md) for design rationale (`D-001`–`D-020`).

```mermaid
flowchart LR
    CSV["Olist CSVs\n(data/raw/, gitignored)"] --> Loader["Loader Job\nsrc/ingestion/load.py"]
    Loader --> DB[("PostgreSQL 16\n9 tables")]
    DB --> SQL["10 SQL Analyses\nsql/analysis/*.sql"]
    DB --> Train["ML Pipeline\nsrc/ml/train.py"]
    Train --> Models["models/ (gitignored)\njoblib + metadata + evaluation"]
    SQL --> API["FastAPI :8000\nsrc/api/main.py"]
    DB --> API
    Models --> API
    API <-->|"proxy /api/*"| Nginx["Nginx + React SPA :8080\nfrontend/"]
```

---

## Measured Results

Every number below comes directly from code executed on this machine (nothing estimated or fabricated).

| Area | Measured Result |
|---|---|
| **PostgreSQL ingestion** (Phase 1) | **`1,550,922`** rows across 9 tables, **`0`** rejects, **`189`** warnings (`166` `carrier < purchase`, `23` `delivered < carrier`); identical counts across 2 runs ([row table below](#ingested-postgresql-row-counts-phase-1)) |
| **SQL analysis** (Phase 2) | 10 queries verified — **`R$ 13,494,400.74`** merchandise revenue (`16.61%` freight share of revenue, `14.24%` of gross); **`8.11%`** late across **all delivered orders** (`7,826 / 96,470`) vs. **`7.99%`** across **reviewed delivered orders** (`7,661 / 95,824`); late orders score **`2.567`** vs. **`4.294`** stars; **`3.04%`** repeat rate ([docs/analysis.md](docs/analysis.md)) |
| **ML model — Phase 3 (`v1.0.0`, active)** | `logreg_unweighted` (22 purchase-time features) — Val ROC-AUC / PR-AUC: **`0.7744` / `0.1692`** (Brier `0.0488`); Holdout Test (touched once): **`0.6686` / `0.1192`** vs. naive `0.5000` / `0.0661`, F1 **`0.1504`** at val max-F1 thr `0.17185`, Brier `0.0673` vs. naive `0.0661` ([docs/model_card.md](docs/model_card.md)) |
| **ML ablation — no `estimated_delivery_days`** | Validation PR-AUC dropped **`0.1692` → `0.0888`**, ROC-AUC **`0.7744` → `0.6396`** |
| **ML experiment — Phase 3b** *(negative result)* | **No promotion** (`v1.0.0` kept). Best Phase 3b XGBoost PR-AUC `0.1665` vs. `v1.0.0` `0.1692` (val bootstrap 95% CI `[-0.0158, +0.0109]`). At assumed `1:5` (`FP:FN`) ratio, test cost was **`5,169`** vs. naive **`4,785`** `cost units` (break-even `~7.18×`) ([docs/model_card.md](docs/model_card.md)) |
| **FastAPI latency** *(measured on this laptop)* | `POST /predict` only (100 sequential local reqs): **`6.47 ms`** p50 / **`9.39 ms`** p95 server `/stats`; **`8.07 ms`** p50 / **`11.51 ms`** p95 client round-trip. Separate mixed 9-request smoke probe incl. uncached SQL analytics: `2.03 ms` p50 / `323.72 ms` p95 (includes cold PostgreSQL query). |
| **Automated tests** | Python: **`86 passed`** (`pytest`, `80` core/live-DB + `6` Phase 3b anti-leakage tests; `backend 3.11` & `3.13` green in CI); Frontend: **`10 passed`** (Vitest `5.1.2` + `jsdom 31.3.0`, `0` `npm audit` vulnerabilities) |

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

---

## Prerequisites

- **Docker Desktop** (for PostgreSQL 16 and full Compose stack)
- **Python 3.11+** (local dev on this laptop used **Python 3.15.3**; Docker uses `python:3.11-slim`; CI tests `3.11` & `3.13`)
- **Node.js 20+ / 22 LTS** (local dev used Node `v26.15.1` / npm `11.21.3`; Docker & CI use `node:22`)
- **Git** (and optionally GNU `make` — PowerShell equivalents are provided below)
- **Olist dataset CSVs** placed in `data/raw/` (gitignored; download from Kaggle: *"Brazilian E-Commerce Public Dataset by Olist"*).

---

## Quick Start: Docker Compose (Fresh Clone)

```powershell
Copy-Item .env.example .env
# Place the 9 Olist CSV files in data/raw/
docker compose up --build
```

- React Dashboard (Nginx): `http://localhost:8080` (proxies `/api/*` → `http://api:8000/`)
- FastAPI Docs: `http://localhost:8000/docs`
- PostgreSQL 16: `localhost:5432`

> **Note:** `models/` is gitignored. On a fresh clone, the API starts **degraded** (`/live` → `200`; `/health`, `/predict`, and `/model/evaluation` → `503`) until you train the model locally and mount `models/`:
> ```powershell
> python -m src.ml.train
> ```
> Stop the stack with `docker compose down`.

---

## Local Development Setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pre-commit install
npm --prefix frontend ci
```

Run services locally:
```powershell
docker compose up -d db
python -m src.ingestion.load          # Run twice to verify identical counts
python -m src.ml.train                # Produces models/* (gitignored)
uvicorn src.api.main:app --reload     # http://localhost:8000
npm --prefix frontend run dev         # http://localhost:5173
```

---

## Command Reference (`make` Targets & PowerShell Equivalents)

| `make` target | PowerShell equivalent | Status |
|---|---|---|
| `make setup` | `python -m pip install --upgrade pip; python -m pip install -e ".[dev]"; pre-commit install` | Available |
| `make lint` | `ruff check .; ruff format --check .` | Available |
| `make test` | `pytest` | Available |
| `make db-up` | `docker compose up -d db` | Available |
| `make ingest` | `python -m src.ingestion.load` | Available |
| `make train` | `python -m src.ml.train` | Available |
| `make api` | `uvicorn src.api.main:app --reload` | Available |
| `make dashboard` | `npm --prefix frontend run dev` | Available |
| `make up` | `docker compose up --build` | Available |
| `make down` | `docker compose down` | Available |

Frontend checks:
```powershell
npm --prefix frontend run typecheck   # npx tsc --noEmit
npm --prefix frontend run lint        # eslint .
npm --prefix frontend test            # vitest run
npm --prefix frontend run build       # vite build
npm --prefix frontend audit           # 0 vulnerabilities
```

---

## Key Design Decisions

- **`psycopg[binary]` v3 + single-transaction `COPY`:** Fast, atomic, idempotent loading of 1.55M rows (`D-002`, `D-011`).
- **Schema matched to real data quirks:** `TEXT` zip prefixes (leading zeros), composite PK `(review_id, order_id)` (789 duplicate `review_id`s), nullable category without hard FK (`LEFT JOIN`), Option A timestamp warnings instead of cascade-dropping 189 orders (`D-008`–`D-010`).
- **Anti-fan-out SQL & explicit denominators:** `SUM(price)` primary revenue with gross shown alongside; `customer_unique_id` for retention; `>= 30` order seller guard with 20/50 sensitivity (`D-013`).
- **Leakage-free ML & honest negative result:** Strict purchase-time allowlist + chronological 70/15/15 split; unweighted Logistic Regression (`v1.0.0`) beat XGBoost on validation; Phase 3b causal history/holiday experiment documented as a negative result with no promotion (`D-015`, `D-019`).
- **Production-style API contracts:** Separate `/live` (`200`) and `/health` (`503` degraded), `extra="forbid"`, server-side derived features, startup `metadata.json` feature-contract check, allowlisted uncached `/analytics/{slug}`, explicit CORS origins, and separated `4xx`/`422`/`5xx` counts in `/stats` (`D-016`, `D-017`).

---

## Security & Trust Notes

- **`joblib` artifact trust:** Model loading uses pickle-based `joblib`, which can execute arbitrary code if artifacts are tampered with. Only load trusted files generated by this repository's training pipeline.
- **No edge security hardening:** FastAPI intentionally omits **authentication**, **rate limiting**, and **HTTPS/TLS termination** for local portfolio use. Production deployments must sit behind an API gateway or reverse proxy.
- **Allowlisted SQL analytics (uncached):** `GET /analytics/{slug}` runs only pre-registered `.sql` files — never user-supplied SQL. Results are uncached (every call hits PostgreSQL live). Late-delivery endpoints include `denominator_note` distinguishing **all delivered orders** (`96,470`, `8.11%` late) from **reviewed delivered orders** (`95,824`, `7.99%` late).
- **CORS allowlist:** Configured via `CORS_ORIGINS` (`5173`/`3000` locally, `8080` + Nginx `/api/` proxy in Compose); wildcard `*` is never used.

---

## Honest Limitations

- **Temporal generalization gap:** `v1.0.0` ROC-AUC fell from `0.7744` (val) to `0.6686` (test) and PR-AUC from `0.1692` to `0.1192`. Unobserved operational shocks (carrier delays, weather, holidays) are *hypothesized* to explain the drop but cannot be verified without carrier logs.
- **Threshold transfer & calibration:** Threshold `0.17185` was tuned on a `5.34%` validation base rate and shifts poorly to the `6.61%` test set. Top calibration bins (`>= 0.60`) have `n < 30` orders and are unreliable.
- **Geographic proxy & confounding:** State one-hot features dominate top coefficients; `MA` contains a **single seller** (`389` orders), confounding seller and state risk.
- **Different coefficient scales:** `StandardScaler` applies only to numeric features; one-hot categorical indicators are unscaled `0/1`.
- **Single-machine reproducibility:** Byte-for-byte `evaluation.json` SHA-256 reproducibility was verified only on the original Windows / Python 3.15.3 laptop environment.
- **Deprecated dev/charting packages:** `recharts@2.15.4` (suggests v3) and `eslint@9.39.5` (EOL) print deprecation notices (`0` `npm audit` vulnerabilities; `vitest` upgraded to `5.1.2` for `tinypool`/`@vitest/mocker` and `jsdom` upgraded to `31.3.0` for `parse5`).

---

## Repository Layout

```text
Customer_Intelligence_Platform/
├── data/raw/                   # gitignored; 9 Olist CSV files
├── db/schema.sql               # PostgreSQL 16 normalized schema
├── src/
│   ├── common/                 # config, db, logging
│   ├── ingestion/              # load.py, validate.py
│   ├── ml/                     # features, evaluate, train, predict, phase3b_*
│   ├── api/                    # FastAPI service, schemas, model_loader, analytics
│   └── dashboard/              # legacy placeholder (React app lives in frontend/)
├── frontend/                   # React 19 + TS + Vite + Recharts + Vitest + nginx.conf
├── sql/analysis/               # 10 verified SQL business queries
├── models/                     # gitignored; joblib + metadata.json + evaluation.json
├── tests/                      # pytest suite + seed_ci_db.py for CI Postgres
├── docs/                       # architecture, decisions, analysis, model_card, images
├── .github/workflows/ci.yml    # 3-job CI (backend matrix + Postgres, frontend, docker)
├── docker-compose.yml          # db, loader, api, frontend (nginx)
├── Dockerfile.api              # Python 3.11-slim non-root API/loader image
├── Dockerfile.dashboard        # Multi-stage Node 22 -> Nginx 1.27 frontend image
├── .dockerignore
├── .env.example
├── Makefile
├── pyproject.toml
└── README.md
```
