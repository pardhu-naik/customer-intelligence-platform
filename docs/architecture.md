# Architecture

## System Overview

The Customer Intelligence Platform combines four containerized runtime components plus an offline ML training step:

```mermaid
flowchart LR
    CSV["Olist CSVs\n(data/raw/, gitignored)"] --> Loader["Loader Job\nsrc/ingestion/load.py\n(validate + COPY)"]
    Loader --> DB[("PostgreSQL 16\n9 normalized tables")]
    Loader --> Logs["Rejects & Warnings\n(data/processed/)"]

    DB --> SQL["10 SQL Analyses\nsql/analysis/*.sql"]
    DB --> Train["ML Training Pipeline\nsrc/ml/train.py"]
    Train --> Artifacts["Model Artifacts\n(models/, gitignored)\njoblib + metadata + evaluation"]

    SQL --> API["FastAPI Service\nsrc/api/main.py\n:8000"]
    DB --> API
    Artifacts --> API

    API <-->|"proxy /api/*"| Nginx["Nginx + React SPA\nfrontend/ (Vite build)\n:8080"]
    Browser["User Browser"] <--> Nginx
```

## Components

| Component | Entry Point | Responsibility |
|---|---|---|
| **PostgreSQL 16** (`db`) | `db/schema.sql` | Normalized storage of 9 Olist tables (`1,550,922` rows) with PK/FK/CHECK constraints and 16 indexes; persistent `pgdata` volume and `pg_isready` healthcheck. |
| **Ingestion Job** (`loader`) | `src/ingestion/load.py` | One-shot validation (`validate.py`) and atomic single-transaction truncate-and-reload via `psycopg` v3 `COPY`. Streams the 1M-row `geolocation` file. |
| **ML Pipeline** (offline) | `src/ml/train.py` | Extracts purchase-time features (`features.py`), splits chronologically 70/15/15, compares Logistic Regression and XGBoost on validation PR-AUC, evaluates test once, saves `models/late_delivery_model.joblib`, `evaluation.json`, and `metadata.json`. |
| **FastAPI Service** (`api`) | `src/api/main.py` | Serves `/live`, `/health`, `/stats`, `/predict`, `/analytics`, `/analytics/{slug}`, and `/model/evaluation`. Validates inputs with Pydantic v2 (`extra="forbid"`), derives `freight_ratio` and `same_state` server-side, checks feature contract parity against `metadata.json` at startup, and enforces explicit CORS origins. |
| **React Frontend** (`frontend`) | `Dockerfile.dashboard` (`nginx:1.27-alpine`) | Multi-stage Vite build served by Nginx. Proxies `/api/*` to `http://api:8000/` inside Docker Compose and caches read queries in memory across tab switches. |

## Training vs. Serving Boundary

- **Offline training** writes `models/late_delivery_model.joblib`, `metadata.json`, and `evaluation.json` to the gitignored `models/` directory.
- **Serving** mounts `./models:/app/models:ro` read-only into the API container — model binaries are never baked into the Docker image.
- If `models/` is empty on a fresh clone, the API starts **degraded** (`/live` returns `200`; `/health`, `/predict`, and `/model/evaluation` return `503`).
- If `models/` exists but `metadata.json`'s `feature_columns` disagrees with the API's Pydantic schema, startup **fails fast** with `ValueError`.

## Security & Trust Assumptions

- **Non-root API container:** `Dockerfile.api` runs Uvicorn as `appuser`, not root.
- **No arbitrary SQL:** `GET /analytics/{slug}` executes only pre-registered `.sql` files from `sql/analysis/`.
- **Explicit CORS allowlist:** Wildcard `*` is never used; local dev uses `CORS_ORIGINS` (`5173`/`3000`) and Compose proxies same-origin via Nginx `/api/`.
- **`joblib` trust assumption:** Pickle-based deserialization executes arbitrary code if model artifacts are tampered with. Only load trusted artifacts produced by this repository's training pipeline.
- **Local portfolio scope:** No authentication, rate limiting, or HTTPS/TLS termination is built into FastAPI; production deployments require an API gateway or reverse proxy.
- **Secrets & data exclusion:** `.env`, `data/`, and `models/` are excluded from both git (`.gitignore`) and Docker build contexts (`.dockerignore`).

## CI Pipeline (`.github/workflows/ci.yml`)

Three parallel jobs run on every push and pull request to `main`:
1. **`backend`:** PostgreSQL 16 service container, Python matrix (`3.11`, `3.13`), `ruff check` + `ruff format --check`, synthetic fixture seed (`tests/seed_ci_db.py`), and `pytest -v` (executes all live DB tests).
2. **`frontend`:** Node 22 LTS, `npm ci`, `npm audit --audit-level=high`, `npx tsc --noEmit`, `npm run lint`, `npm test` (Vitest), and `npm run build`.
3. **`docker`:** Builds both `Dockerfile.api` and `Dockerfile.dashboard` (no registry push).
