# Run everything from the repository root. Backend commands run inside backend/, frontend commands inside frontend/.
BACKEND  := backend
FRONTEND := frontend
PY       := $(BACKEND)/.venv/bin
# The interpreter that creates the virtualenv: any Python 3.12 or newer (override: make setup PYTHON=python3.13).
PYTHON   ?= python3

.DEFAULT_GOAL := help
.PHONY: help setup db migrate seed seed-showcase reset run dispatch test lint format walkthrough er-diagram ui-install ui ui-build

help:       ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

setup:      ## create the backend virtualenv and install both projects (needs Python 3.12 or newer)
	@$(PYTHON) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "make setup needs Python 3.12 or newer; $(PYTHON) is " + sys.version.split()[0] + ". Install a newer one, or run: make setup PYTHON=python3.12")'
	$(PYTHON) -m venv $(BACKEND)/.venv && $(PY)/pip install -e "$(BACKEND)[dev]"
	cd $(FRONTEND) && npm install

# ---------------------------------------------------------------------------------------------------- database
db:         ## start Postgres (Docker) on :5432
	docker compose up -d --wait db
migrate:    ## apply the schema (Alembic)
	cd $(BACKEND) && .venv/bin/alembic upgrade head
seed:       ## DEMO dataset: FACILITY-1 / FACILITY-2, ADMIN-1/2, REVIEWER-1/2/3, no cases
	cd $(BACKEND) && .venv/bin/python -m scripts.seed
seed-showcase: ## the larger showcase cast plus six demo cases
	cd $(BACKEND) && .venv/bin/python -m scripts.seed --dataset showcase
reset:      ## drop and rebuild the database with the DEMO dataset (SEED=seed-showcase for the showcase); dev machines only
	docker compose exec -T db psql -U postgres -c 'DROP DATABASE IF EXISTS prior_auth WITH (FORCE)' -c 'CREATE DATABASE prior_auth'
	$(MAKE) migrate
	cd $(BACKEND) && .venv/bin/python -c "import shutil; shutil.rmtree('storage', ignore_errors=True)"
	$(MAKE) $(or $(SEED),seed)

# ---------------------------------------------------------------------------------------------------- backend
run:        ## API on :8100 (Swagger at /docs)
	cd $(BACKEND) && .venv/bin/uvicorn app.main:create_app --factory --reload --port 8100
dispatch:   ## send queued decision-letter faxes (add ARGS="--loop 15" to keep running)
	cd $(BACKEND) && .venv/bin/python -m scripts.dispatch_letters $(ARGS)
test:       ## backend tests (each run builds its own throwaway databases)
	cd $(BACKEND) && .venv/bin/pytest -q
lint:       ## ruff (backend); eslint, prettier and tsc (frontend)
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd $(FRONTEND) && npm run lint && npm run format:check && npm run typecheck
format:     ## auto-format both sides
	cd $(BACKEND) && .venv/bin/ruff format . && .venv/bin/ruff check --fix .
	cd $(FRONTEND) && npm run format && npm run lint:fix

# ---------------------------------------------------------------------------------------------------- docs
walkthrough: ## rebuild docs/WALKTHROUGH.html from the markdown
	cd $(BACKEND) && .venv/bin/python -m scripts.build_walkthrough_html
er-diagram: ## regenerate docs/ER_DIAGRAM.md from the live database
	cd $(BACKEND) && .venv/bin/python -m scripts.build_er_diagram

# ---------------------------------------------------------------------------------------------------- frontend
ui-install: ## npm install
	cd $(FRONTEND) && npm install
ui:         ## React UI on :5173 (proxies /api to :8100)
	cd $(FRONTEND) && npm run dev
ui-build:   ## production build
	cd $(FRONTEND) && npm run build
