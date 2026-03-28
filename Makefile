.PHONY: help install dev test lint run docker-up docker-down clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies
	pip install -e .

dev: ## Install with dev dependencies
	pip install -e ".[dev]"

test: ## Run tests
	pytest tests/ -v --tb=short

test-cov: ## Run tests with coverage
	pytest tests/ -v --cov=openguild --cov-report=term-missing

lint: ## Run linter
	ruff check openguild/ tests/
	mypy openguild/ --ignore-missing-imports

format: ## Format code
	ruff format openguild/ tests/

run: ## Run the server locally
	python -m openguild.main

docker-up: ## Start all services with Docker
	docker compose up -d

docker-down: ## Stop all services
	docker compose down

docker-logs: ## Follow logs
	docker compose logs -f api

docker-build: ## Rebuild and start
	docker compose up -d --build

db-init: ## Initialize database tables
	python -c "import asyncio; from openguild.db import init_db; asyncio.run(init_db())"

db-migrate: ## Run Alembic migrations
	alembic upgrade head

db-revision: ## Create new migration
	alembic revision --autogenerate -m "$(msg)"

clean: ## Remove build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null
	find . -name '*.pyc' -delete 2>/dev/null
	rm -rf .pytest_cache dist build *.egg-info

health: ## Check API health
	curl -s http://localhost:8741/api/health | python -m json.tool

agents: ## List agents
	curl -s http://localhost:8741/api/agents | python -m json.tool

guilds: ## List guilds
	curl -s http://localhost:8741/api/guilds | python -m json.tool

traces: ## Get trace stats
	curl -s http://localhost:8741/api/traces/stats | python -m json.tool

efficiency: ## Get efficiency rankings
	curl -s http://localhost:8741/api/efficiency | python -m json.tool
