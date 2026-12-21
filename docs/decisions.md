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
