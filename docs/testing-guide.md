# SentinelAI Testing & AI Evaluation Guide (`SPEC-012`)

All Python, frontend, and evaluation suites run inside **Podman** containers. Do not create host virtual environments or install host packages.

## Profile A — Fast Local & PR CI (Deterministic, Zero External Dependencies)

```bash
# Python lint and formatting
podman compose run --rm app uv run ruff check .
podman compose run --rm app uv run ruff format --check .

# Python unit, component, contract, security, performance, and evaluation tests
podman compose run --rm app uv run pytest -v -m "not integration"

# Deterministic evaluation CLI with baseline regression check
podman compose run --rm app uv run python -m src.eval.cli --profile profile_a --baseline tests/evaluation/baselines/v1.0.0-mock-baseline.json

# Frontend typecheck, unit/component tests, and production build
podman compose run --rm frontend npm run typecheck
podman compose run --rm frontend npm test
podman compose run --rm frontend npm run build
```

## Profile B — Integration Tests (PostgreSQL + Alembic + Checkpoint Recovery)

```bash
podman compose --profile postgres up -d postgres
podman compose run --rm -e SENTINEL_DATABASE__URL=postgresql+psycopg://sentinel:sentinel@postgres:5432/sentinel app uv run pytest -v -m integration
```

## Profile C — Full Local Stack

```bash
podman compose --profile postgres up -d
```

## Profile D — Scheduled / Release AI Evaluation (Pinned Model)

```bash
podman compose run --rm app uv run python -m src.eval.cli \
  --profile profile_d \
  --provider ollama \
  --model qwen2.5:7b \
  --seed 42 \
  --baseline tests/evaluation/baselines/v1.0.0-mock-baseline.json \
  --output-dir tests/evaluation/reports
```
