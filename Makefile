# Common developer tasks. Run `make help` for the list.
PY ?= python3
VENV ?= backend/.venv
BIN := $(VENV)/bin

.PHONY: help install frontend lint format test cov security check demo run bot reminders docker-up docker-prod smoke clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

install: ## Create venv, install backend + frontend deps, enable git hooks
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -r backend/requirements-dev.txt
	cd frontend && npm ci --no-audit --no-fund
	[ -f .env ] || cp .env.example .env
	$(BIN)/pre-commit install || true

frontend: ## Build the React cabinet into frontend/dist (served by FastAPI)
	cd frontend && npm run build

lint: ## Ruff for the backend, oxlint + tsc for the frontend
	cd backend && ../$(BIN)/ruff check . && ../$(BIN)/ruff format --check .
	cd frontend && npm run lint && npx tsc -b

format: ## Auto-fix lint issues and format
	cd backend && ../$(BIN)/ruff check . --fix && ../$(BIN)/ruff format .

test: frontend ## Run the backend test suite (needs the built cabinet)
	cd backend && ../$(BIN)/python -m pytest -q

cov: frontend ## Tests with coverage report
	cd backend && ../$(BIN)/python -m pytest -q --cov=app --cov-report=term-missing

security: ## Static security scan + dependency audit
	cd backend && ../$(BIN)/bandit -q -r app -ll && ../$(BIN)/pip-audit -r requirements.txt
	cd frontend && npm audit --omit=dev

check: lint test security ## Everything CI runs

demo: ## Seed a demo studio (login demo@openslot.local / demo-password)
	cd backend && ../$(BIN)/python ../scripts/seed_demo.py

run: ## Start the API with autoreload on http://127.0.0.1:8000
	cd backend && ../$(BIN)/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

bot: ## Start the Telegram bot supervisor (long-polling locally)
	cd backend && ../$(BIN)/python -m app.bot.run

reminders: ## Start the reminders worker
	cd backend && ../$(BIN)/python -m app.workers.reminders

docker-up: ## Local stack: Postgres, Redis, API, bot
	docker compose up --build

docker-prod: ## Production stack (needs a real .env)
	docker compose -f docker-compose.prod.yml up -d --build

smoke: ## Smoke-test a running instance: make smoke URL=https://host
	$(BIN)/python scripts/smoke.py $(or $(URL),http://127.0.0.1:8000)

clean: ## Remove caches and build output
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf backend/.pytest_cache backend/.ruff_cache backend/.coverage backend/htmlcov frontend/dist
