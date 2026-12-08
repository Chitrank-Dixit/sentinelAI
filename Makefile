.PHONY: help up up-web up-postgres up-full down build logs config-check lint format test test-ops test-integration eval smoke frontend-test frontend-build frontend-check

help:
	@echo "SentinelAI Podman Operations & Quality Targets:"
	@echo "  up               Start core backend (app)"
	@echo "  up-web           Start backend + Next.js frontend (--profile web)"
	@echo "  up-postgres      Start backend + frontend + PostgreSQL"
	@echo "  up-full          Start full stack (app, frontend, LGTM observability)"
	@echo "  down             Stop and remove containers (preserves volumes)"
	@echo "  build            Build container images"
	@echo "  logs             Follow container logs"
	@echo "  config-check     Validate compose.yaml configuration"
	@echo "  lint             Run Ruff lint and format checks in Podman"
	@echo "  format           Format Python code with Ruff in Podman"
	@echo "  test             Run Profile A Python test suite in Podman"
	@echo "  test-ops         Run SPEC-013 operations tests in Podman"
	@echo "  test-integration Run Profile B PostgreSQL integration tests in Podman"
	@echo "  eval             Run deterministic AI evaluation suite against v1.0.0 baseline"
	@echo "  smoke            Start app and run live mock-model smoke test"
	@echo "  frontend-test    Run frontend Vitest suite in Podman"
	@echo "  frontend-build   Run frontend Next.js production build in Podman"
	@echo "  frontend-check   Run frontend typecheck, tests, and production build"

up:
	podman compose up -d app

up-web:
	podman compose --profile web up -d --build

up-postgres:
	podman compose --profile postgres --profile web up -d

up-full:
	podman compose --profile full up -d

down:
	podman compose --profile "*" down

build:
	podman compose build

logs:
	podman compose logs -f

config-check:
	podman compose config --quiet

lint:
	podman compose run --rm app uv run ruff check .
	podman compose run --rm app uv run ruff format --check .

format:
	podman compose run --rm app uv run ruff format .

test:
	podman compose run --rm app uv run pytest -v -m "not integration"

test-ops:
	podman compose run --rm app uv run pytest -v tests/test_spec013_ops.py

test-integration:
	podman compose --profile postgres up -d postgres
	podman compose run --rm -e SENTINEL_DATABASE__URL=postgresql+psycopg://sentinel:sentinel@postgres:5432/sentinel app uv run pytest -v -m integration

eval:
	podman compose run --rm app uv run python -m src.eval.cli --profile profile_a --baseline tests/evaluation/baselines/v1.0.0-mock-baseline.json

smoke:
	podman compose up -d app
	podman compose run --rm app uv run python -m src.ops.smoke --target-url http://app:8000 --mock-model

frontend-test:
	podman compose run --rm frontend npm test

frontend-build:
	podman compose run --rm frontend npm run build

frontend-check:
	podman compose run --rm frontend npm run typecheck
	podman compose run --rm frontend npm test
	podman compose run --rm frontend npm run build
