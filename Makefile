.PHONY: dev test lint migrate seed clean install format typecheck ci

# Development
dev:
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

install:
	uv sync --all-extras

# Database
migrate:
	uv run alembic upgrade head

migrate-down:
	uv run alembic downgrade -1

migrate-new:
	@read -p "Migration message: " msg; \
	uv run alembic revision --autogenerate -m "$$msg"

seed:
	uv run python scripts/seed.py

# Testing
test:
	uv run pytest -v --tb=short

test-cov:
	uv run pytest -v --cov=app --cov=agent --cov-report=term-missing --cov-report=html

test-unit:
	uv run pytest tests/unit -v

test-integration:
	uv run pytest tests/integration -v

# Linting and formatting
lint:
	uv run ruff check app agent tests scripts
	uv run ruff format --check app agent tests scripts

format:
	uv run ruff check --fix app agent tests scripts
	uv run ruff format app agent tests scripts

typecheck:
	uv run mypy app agent

# CI pipeline
ci: lint typecheck test

# Docker
docker-build:
	docker compose build

docker-up:
	docker compose up -d

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f api

# Cleanup
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name htmlcov -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name ".coverage" -delete 2>/dev/null || true

# Help
help:
	@echo "VoiceDesk Development Commands"
	@echo ""
	@echo "Development:"
	@echo "  make dev          - Run development server with hot reload"
	@echo "  make install      - Install all dependencies with uv"
	@echo ""
	@echo "Database:"
	@echo "  make migrate      - Run database migrations"
	@echo "  make migrate-down - Rollback last migration"
	@echo "  make migrate-new  - Create new migration"
	@echo "  make seed         - Seed database with sample data"
	@echo ""
	@echo "Testing:"
	@echo "  make test         - Run all tests"
	@echo "  make test-cov     - Run tests with coverage"
	@echo "  make test-unit    - Run unit tests only"
	@echo "  make test-integration - Run integration tests only"
	@echo ""
	@echo "Code Quality:"
	@echo "  make lint         - Run linters (ruff)"
	@echo "  make format       - Format code"
	@echo "  make typecheck    - Run type checker (mypy)"
	@echo "  make ci           - Run full CI pipeline"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-build - Build Docker images"
	@echo "  make docker-up    - Start services"
	@echo "  make docker-down  - Stop services"
	@echo "  make docker-logs  - Follow API logs"
