.PHONY: setup lint test db-up ingest train api dashboard up down

PYTHON ?= python

setup:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check .
	ruff format --check .

test:
	pytest

db-up:
	docker compose up -d db

ingest:
	$(PYTHON) -m src.ingestion.load

train:
	$(PYTHON) -m src.ml.train

api:
	@echo "Planned for Phase 4: uvicorn src.api.main:app --reload"

dashboard:
	@echo "Planned for Phase 5: streamlit run src/dashboard/app.py"

up:
	@echo "Planned for Phase 6: docker compose up --build"

down:
	@echo "Planned for Phase 6: docker compose down"
