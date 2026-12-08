"""Draft 2020-12 JSON Schema exporter for SentinelAI contracts (SPEC-007 §17)."""

import json
from pathlib import Path
from typing import Any

import yaml
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel

from src.schemas.api import ApiErrorResponse, ResyncRequiredPayload, SSEEventEnvelope
from src.schemas.audit import AuditEvent
from src.schemas.evaluation import EvaluationResult, SyntheticScenario
from src.schemas.evidence import EvidenceItem, ProviderQueryResult
from src.schemas.incident import HumanReviewFeedback
from src.schemas.investigation import Hypothesis, InvestigationPlan, InvestigationState, RCAReport

DRAFT_2020_12_DIALECT = "https://json-schema.org/draft/2020-12/schema"

SCHEMA_REGISTRY: dict[str, tuple[type[BaseModel], str]] = {
    "evidence/evidence.schema.json": (
        EvidenceItem,
        "https://sentinelai.local/schemas/v1/evidence/evidence.schema.json",
    ),
    "evidence/evidence-retrieval-result.schema.json": (
        ProviderQueryResult,
        "https://sentinelai.local/schemas/v1/evidence/evidence-retrieval-result.schema.json",
    ),
    "investigation/investigation-plan.schema.json": (
        InvestigationPlan,
        "https://sentinelai.local/schemas/v1/investigation/investigation-plan.schema.json",
    ),
    "investigation/investigation-state.schema.json": (
        InvestigationState,
        "https://sentinelai.local/schemas/v1/investigation/investigation-state.schema.json",
    ),
    "hypothesis/hypothesis.schema.json": (
        Hypothesis,
        "https://sentinelai.local/schemas/v1/hypothesis/hypothesis.schema.json",
    ),
    "rca/rca-report.schema.json": (
        RCAReport,
        "https://sentinelai.local/schemas/v1/rca/rca-report.schema.json",
    ),
    "review/human-review.schema.json": (
        HumanReviewFeedback,
        "https://sentinelai.local/schemas/v1/review/human-review.schema.json",
    ),
    "audit/audit-event.schema.json": (
        AuditEvent,
        "https://sentinelai.local/schemas/v1/audit/audit-event.schema.json",
    ),
    "evaluation/synthetic-scenario.schema.json": (
        SyntheticScenario,
        "https://sentinelai.local/schemas/v1/evaluation/synthetic-scenario.schema.json",
    ),
    "evaluation/evaluation-result.schema.json": (
        EvaluationResult,
        "https://sentinelai.local/schemas/v1/evaluation/evaluation-result.schema.json",
    ),
    "events/investigation-event.schema.json": (
        SSEEventEnvelope,
        "https://sentinelai.local/schemas/v1/events/investigation-event.schema.json",
    ),
    "events/resync-required.schema.json": (
        ResyncRequiredPayload,
        "https://sentinelai.local/schemas/v1/events/resync-required.schema.json",
    ),
}


def build_draft_2020_12_schema(model: type[BaseModel], schema_id: str) -> dict[str, Any]:
    """Generate a JSON Schema Draft 2020-12 dictionary from a Pydantic v2 model."""
    raw = model.model_json_schema()
    return {
        "$schema": DRAFT_2020_12_DIALECT,
        "$id": schema_id,
        **raw,
    }


def export_all_schemas(output_dir: Path) -> list[Path]:
    """Export all registered SentinelAI contracts as Draft 2020-12 JSON Schema files."""
    written: list[Path] = []
    for rel_path, (model, schema_id) in SCHEMA_REGISTRY.items():
        target = output_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = build_draft_2020_12_schema(model, schema_id)
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(target)
    return written


def export_openapi_specs(app: Any, output_dir: Path) -> list[Path]:
    """Export OpenAPI 3.1.x YAML specifications for public and internal APIs (SPEC-008 §18)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    public_routes = [
        r
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v1")
        or getattr(r, "path", "") in {"/health", "/ready"}
    ]
    internal_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/internal/v1")]

    public_spec = get_openapi(
        title="SentinelAI Public REST & SSE API",
        version=getattr(app, "version", "0.2.0"),
        openapi_version="3.1.0",
        routes=public_routes,
    )
    public_spec.setdefault("components", {}).setdefault("schemas", {})["ApiErrorResponse"] = (
        ApiErrorResponse.model_json_schema()
    )
    public_path = output_dir / "public-api.yaml"
    public_path.write_text(yaml.safe_dump(public_spec, sort_keys=False), encoding="utf-8")
    written.append(public_path)

    internal_spec = get_openapi(
        title="SentinelAI Go-to-Python Internal API",
        version=getattr(app, "version", "0.2.0"),
        openapi_version="3.1.0",
        routes=internal_routes,
    )
    internal_components = internal_spec.setdefault("components", {})
    internal_components.setdefault("schemas", {})["ApiErrorResponse"] = (
        ApiErrorResponse.model_json_schema()
    )
    internal_components["securitySchemes"] = {
        "InternalTokenAuth": {
            "type": "apiKey",
            "in": "header",
            "name": "X-Internal-Token",
        }
    }
    internal_spec["security"] = [{"InternalTokenAuth": []}]
    go_to_py_path = output_dir / "go-to-python-internal-api.yaml"
    go_to_py_path.write_text(yaml.safe_dump(internal_spec, sort_keys=False), encoding="utf-8")
    written.append(go_to_py_path)

    py_to_go_spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {
            "title": "SentinelAI Python-to-Go Internal API",
            "version": getattr(app, "version", "0.2.0"),
        },
        "security": [{"InternalTokenAuth": []}],
        "paths": {
            "/internal/v1/incidents/{incident_id}/context": {
                "get": {
                    "summary": "Retrieve validated incident context",
                    "parameters": [
                        {
                            "name": "incident_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"200": {"description": "Incident context"}},
                }
            },
            "/internal/v1/services/{service_id}/context": {
                "get": {
                    "summary": "Retrieve service metadata and telemetry identifiers",
                    "parameters": [
                        {
                            "name": "service_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"200": {"description": "Service context"}},
                }
            },
            "/internal/v1/investigations/{investigation_id}/events": {
                "post": {
                    "summary": "Submit persisted progress event notification",
                    "parameters": [
                        {
                            "name": "investigation_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"202": {"description": "Event accepted"}},
                }
            },
            "/internal/v1/investigations/{investigation_id}/status": {
                "post": {
                    "summary": "Report AI execution lifecycle update",
                    "parameters": [
                        {
                            "name": "investigation_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"200": {"description": "Status updated"}},
                }
            },
        },
        "components": {
            "securitySchemes": {
                "InternalTokenAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-Internal-Token",
                }
            },
            "schemas": {
                "ApiErrorResponse": ApiErrorResponse.model_json_schema(),
                "SSEEventEnvelope": SSEEventEnvelope.model_json_schema(),
            },
        },
    }
    py_to_go_path = output_dir / "python-to-go-internal-api.yaml"
    py_to_go_path.write_text(yaml.safe_dump(py_to_go_spec, sort_keys=False), encoding="utf-8")
    written.append(py_to_go_path)

    return written
