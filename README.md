# SentinelAI

Self-hosted, AI-powered Site Reliability Engineering (SRE) copilot engine built with **FastAPI**, **LangGraph**, **Pydantic v2**, **SQLAlchemy (async) + Alembic**, and **Podman + `uv`**.

SentinelAI investigates software incidents by collecting read-only telemetry from Grafana LGTM (**Loki**, **Prometheus**, **Tempo**), normalizing evidence with source provenance and secret redaction, generating evidence-backed root-cause hypotheses within strict execution budgets, and producing versioned 12-section RCA reports with human-in-the-loop review.

---

## Architecture & Project Structure

```text
├── specs/                    # Product, SRS, and Use Case specifications (SPEC-001 – SPEC-003)
├── docs/reviews/             # Specification review reports
├── alembic/                  # Database migrations (SQLite / PostgreSQL)
├── src/
│   ├── api/routes.py         # FastAPI REST & SSE endpoints (/health, /metrics, /v1/*)
│   ├── engine/
│   │   ├── graph.py          # LangGraph investigation workflow
│   │   ├── guardrails.py     # Execution budgets, transitions, cooperative cancellation
│   │   ├── investigators.py  # Service-aware telemetry query builders
│   │   ├── runner.py         # Async task orchestration, SSE replay, startup recovery
│   │   └── state_store.py    # StateStore protocol, InMemoryStateStore, FileCheckpointStateStore
│   ├── eval/                 # Synthetic incident evaluation scenarios & scorer
│   ├── llm/client.py         # ModelClient protocol, DeterministicMockModelClient, LangChainModelClient
│   ├── persistence/          # SQLAlchemy async ORM models, repositories, and in-memory stores
│   ├── providers/            # Loki, Prometheus, Tempo adapters, ProviderRegistry, redaction
│   ├── schemas/              # Strict Pydantic v2 domain contracts
│   ├── config.py             # AppConfig (BaseSettings) & ExecutionLimits
│   ├── logging_config.py     # Structured JSON logging with correlation IDs & secret redaction
│   └── main.py               # FastAPI application factory & Uvicorn entrypoint
├── tests/                    # Headless pytest suite (86 tests)
├── Containerfile             # Multi-stage Python 3.12 + uv container image
├── compose.yaml              # Podman Compose services (app + optional postgres profile)
└── pyproject.toml            # Project dependencies, Ruff, and Pytest configuration
```

---

## Prerequisites

- **Podman** and **Podman Compose** (all Python runtimes, `uv` operations, linters, and tests run inside containers; no host `.venv` required).

---

## Quick Start (Podman Compose)

### 1. Build and Start the Application

```bash
# Start with persistent SQLite storage (sentinel_data volume) on http://localhost:8000
podman compose up --build
```

To run with the optional PostgreSQL service:

```bash
podman compose --profile postgres up --build
```

### 2. Run Database Migrations (Optional for SQLite dev, required for PostgreSQL)

```bash
podman compose run --rm app uv run alembic upgrade head
```

---

## Testing & Code Quality

All checks execute inside the Podman container via `uv`:

```bash
# Run headless pytest suite (86 tests)
podman compose run --rm app uv run pytest -v

# Run Ruff linter and formatter checks
podman compose run --rm app uv run ruff check .
podman compose run --rm app uv run ruff format --check .
```

---

## Key API Endpoints

| Area | Endpoints |
|---|---|
| **Operations** | `GET /health`, `GET /metrics`, `GET /v1/audit-events` |
| **Incidents** | `POST /v1/incidents`, `GET /v1/incidents`, `GET /v1/incidents/{id}`, `PATCH /v1/incidents/{id}`, `POST /v1/incidents/{id}/transition`, `GET /v1/incidents/{id}/investigations` |
| **Service Registry** | `POST /v1/services`, `GET /v1/services`, `GET /v1/services/{id}`, `PATCH /v1/services/{id}`, `POST /v1/services/{id}/activate`, `POST /v1/services/{id}/deactivate` |
| **Investigations** | `POST /v1/investigations`, `GET /v1/investigations/{id}`, `POST /v1/investigations/{id}/cancel`, `POST /v1/investigations/{id}/resume`, `POST /v1/investigations/{id}/review` |
| **Evidence & Reports** | `GET /v1/investigations/{id}/evidence`, `GET /v1/investigations/{id}/report?format=json\|markdown`, `GET /v1/investigations/{id}/events` (SSE with `Last-Event-ID` replay) |
| **Integrations** | `GET /v1/integrations/observability`, `PUT /v1/integrations/observability/{provider}`, `POST /v1/integrations/observability/{provider}/test`, `GET /v1/integrations/model`, `PUT /v1/integrations/model`, `POST /v1/integrations/model/test` |

---

## Configuration

Settings are loaded via `AppConfig` (`src/config.py`) using the `SENTINEL_` prefix and `__` nested delimiter:

- `SENTINEL_APP_ENV` (default: `development`)
- `SENTINEL_PORT` (default: `8000`)
- `SENTINEL_LOG_LEVEL` (default: `INFO`)
- `SENTINEL_DATABASE__URL` (default in-memory `sqlite+aiosqlite:///:memory:`; `compose.yaml` sets `sqlite+aiosqlite:////app/data/sentinel.db`)
- `SENTINEL_LIMITS__MAX_ITERATIONS`, `SENTINEL_LIMITS__MAX_TOOL_CALLS`, `SENTINEL_LIMITS__MAX_DURATION_SECONDS`, `SENTINEL_LIMITS__MAX_EVIDENCE_ITEMS`
- `SENTINEL_MODEL__PROVIDER` (`mock`, `openai_compatible`, `ollama`, `anthropic`), `SENTINEL_MODEL__MODEL_NAME`, `SENTINEL_MODEL__BASE_URL`, `SENTINEL_MODEL__API_KEY`
- `SENTINEL_OBSERVABILITY__LOKI__*`, `SENTINEL_OBSERVABILITY__PROMETHEUS__*`, `SENTINEL_OBSERVABILITY__TEMPO__*`
