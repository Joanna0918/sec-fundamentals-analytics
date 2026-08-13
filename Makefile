SHELL := /bin/bash

PYTHON ?= python3.11
VENV := .venv
VENV_PYTHON := $(VENV)/bin/python
VENV_PIP_COMPILE := $(VENV)/bin/pip-compile
VENV_RUFF := $(VENV)/bin/ruff
VENV_MYPY := $(VENV)/bin/mypy
SEC_DATA_ROOT ?= data
DAGSTER_HOME ?= $(abspath $(SEC_DATA_ROOT)/dagster)
DEMO_ROOT ?= $(CURDIR)/demo/live-2026-08-07
DEMO_DUCKDB ?= $(DEMO_ROOT)/active.duckdb

.PHONY: help install lock format lint test test-python test-integration dbt-build test-api test-frontend \
	ingest-fixtures refresh-fixtures reproduce-fixtures live-sec-smoke publish-existing-live \
	verify-demo demo-api demo api frontend dev

help:
	@echo "Bootstrap"
	@echo "  make install           Create .venv and install locked dependencies"
	@echo "  make lock              Regenerate requirements.lock from pyproject.toml"
	@echo "Quality"
	@echo "  make format            Format Python sources and tests"
	@echo "  make lint              Check formatting, lint, and types"
	@echo "  make test-python       Run the Python unit tests"
	@echo "  make test-integration  Run the implemented integration tests"
	@echo "  make test              Run the implemented aggregate checks"
	@echo "Reproduce and inspect"
	@echo "  make verify-demo       Verify the committed live SEC evidence bundle"
	@echo "  make demo              Verify and serve the live demo API and frontend"
	@echo "  make reproduce-fixtures  Rebuild the deterministic fixture platform"
	@echo "Pipeline and development"
	@echo "  make ingest-fixtures   Materialize fixture ingestion assets"
	@echo "  make refresh-fixtures  Build and publish a fixture warehouse"
	@echo "  make live-sec-smoke    Ingest live SEC data through Parquet without publishing"
	@echo "  make publish-existing-live  Publish current live Parquet without SEC requests"
	@echo "  make dbt-build         Build and test dbt models"
	@echo "  make test-api          Run API contract tests"
	@echo "  make test-frontend     Run frontend tests"
	@echo "  make api               Start FastAPI"
	@echo "  make frontend          Start the Vite frontend"
	@echo "  make dev               Start API and frontend development servers"

$(VENV)/bin/pip:
	$(PYTHON) -m venv $(VENV)
	$(VENV_PYTHON) -m pip install --upgrade pip

install: $(VENV)/bin/pip requirements.lock
	$(VENV_PYTHON) -m pip install --requirement requirements.lock
	$(VENV_PYTHON) -m pip install --no-deps --editable .

lock: $(VENV)/bin/pip
	$(VENV_PYTHON) -m pip install pip-tools
	$(VENV_PIP_COMPILE) --extra dev --strip-extras --output-file requirements.lock pyproject.toml

format:
	$(VENV_RUFF) format ingestion orchestration api scripts tests
	$(VENV_RUFF) check --fix ingestion orchestration api scripts tests

lint:
	$(VENV_RUFF) format --check ingestion orchestration api scripts tests
	$(VENV_RUFF) check ingestion orchestration api scripts tests
	$(VENV_MYPY) ingestion orchestration api scripts tests

test-python:
	$(VENV_PYTHON) -m pytest tests/unit

test-integration:
	$(VENV_PYTHON) -m pytest tests/integration

test: lint test-python test-integration test-api test-frontend

dbt-build:
	@test -f warehouse/dbt_project.yml || { echo "missing warehouse/dbt_project.yml"; exit 2; }
	cd warehouse && ../$(VENV)/bin/dbt build --profiles-dir .

test-api:
	$(VENV_PYTHON) -m pytest tests/contract

test-frontend:
	@test -f frontend/package.json || { echo "missing frontend/package.json"; exit 2; }
	npm --prefix frontend run lint
	npm --prefix frontend test
	npm --prefix frontend run build

ingest-fixtures:
	@test -f orchestration/definitions.py || { echo "missing orchestration/definitions.py"; exit 2; }
	mkdir -p "$(DAGSTER_HOME)"
	cp config/dagster.yaml "$(DAGSTER_HOME)/dagster.yaml"
	DAGSTER_HOME="$(DAGSTER_HOME)" $(VENV)/bin/dagster asset materialize \
		--module-name orchestration.definitions \
		--select 'company_universe,sec_submissions_raw,sec_companyfacts_raw,normalized_parquet'

refresh-fixtures:
	@test -f orchestration/definitions.py || { echo "missing orchestration/definitions.py"; exit 2; }
	mkdir -p "$(DAGSTER_HOME)"
	cp config/dagster.yaml "$(DAGSTER_HOME)/dagster.yaml"
	DAGSTER_HOME="$(DAGSTER_HOME)" $(VENV)/bin/dagster asset materialize \
		--module-name orchestration.definitions --select '*'

reproduce-fixtures:
	SEC_DATA_MODE=fixtures DBT_DATA_MODE=fixtures $(MAKE) refresh-fixtures

live-sec-smoke:
	@test "$${SEC_DATA_MODE:-}" = "live" || { echo "SEC_DATA_MODE=live is required"; exit 2; }
	@test -n "$${SEC_USER_AGENT:-}" || { echo "SEC_USER_AGENT is required in live mode"; exit 2; }
	@mkdir -p "$(DAGSTER_HOME)"
	@cp config/dagster.yaml "$(DAGSTER_HOME)/dagster.yaml"
	DAGSTER_HOME="$(DAGSTER_HOME)" $(VENV)/bin/dagster asset materialize \
		--module-name orchestration.definitions \
		--select 'company_universe,sec_submissions_raw,sec_companyfacts_raw,normalized_parquet'

publish-existing-live:
	@test -d "$(SEC_DATA_ROOT)/parquet/filings" || { echo "missing filings Parquet"; exit 2; }
	@test -d "$(SEC_DATA_ROOT)/parquet/facts" || { echo "missing facts Parquet"; exit 2; }
	@test -d "$(SEC_DATA_ROOT)/parquet/rejections" || { echo "missing rejections Parquet"; exit 2; }
	@test -e "$(DAGSTER_HOME)/storage/normalized_parquet" || { echo "missing normalized_parquet Dagster materialization"; exit 2; }
	mkdir -p "$(DAGSTER_HOME)"
	cp config/dagster.yaml "$(DAGSTER_HOME)/dagster.yaml"
	DBT_DATA_MODE=live DAGSTER_HOME="$(DAGSTER_HOME)" \
		$(VENV)/bin/dagster asset materialize \
		--module-name orchestration.definitions \
		--select 'dbt_models,warehouse_validation,api_ready_snapshot'

api:
	@test -f api/app.py || { echo "missing api/app.py"; exit 2; }
	$(VENV)/bin/uvicorn api.app:app --reload

frontend:
	@test -f frontend/package.json || { echo "missing frontend/package.json"; exit 2; }
	npm --prefix frontend run dev

verify-demo:
	$(VENV_PYTHON) -m scripts.verify_live_demo "$(DEMO_ROOT)"

demo-api:
	API_DUCKDB_PATH="$(DEMO_DUCKDB)" $(VENV)/bin/uvicorn api.app:app --reload

demo: verify-demo
	API_DUCKDB_PATH="$(DEMO_DUCKDB)" $(MAKE) --jobs=2 api frontend

dev:
	$(MAKE) --jobs=2 api frontend
