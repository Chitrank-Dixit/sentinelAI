# SPEC-008: API and Event Contracts

| Field | Value |
|---|---|
| Document ID | SPEC-008 |
| Title | API and Event Contracts |
| Version | 1.1 |
| Status | Draft for review (Revised per SPEC-008-review.md) |
| Parent specifications | SPEC-001 through SPEC-007 |
| Owner | SentinelAI Architecture |
| Target path | `specs/spec8.md` (canonical) / `docs/03-api/api-and-event-contracts.md` |
| Last updated | 2026-12-08 |

---

## 1. Purpose

This specification defines the API and event communication contracts between SentinelAI's frontend, Go backend, Python AI Engine, PostgreSQL-backed services, and external observability integrations.

It establishes:

- Public REST API contracts.
- Internal service-to-service API contracts.
- Investigation dispatch and lifecycle operations.
- Evidence, hypothesis, and RCA retrieval interfaces.
- Human review and feedback interfaces.
- Server-Sent Events (SSE) for investigation progress.
- Standard request and response structures.
- Error handling.
- Idempotency and retry behavior.
- Pagination and filtering.
- Authentication and internal service communication requirements.
- API versioning and compatibility.
- OpenAPI and event schema organization.

The objective is to provide a stable interface between independently implemented components without exposing internal implementation details to consumers.

## 2. Scope

### 2.1 In scope

1. Public Go REST APIs.
2. Internal Go-to-Python APIs.
3. Internal Python-to-Go evidence APIs.
4. Investigation dispatch.
5. Investigation status and lifecycle operations.
6. Evidence, hypothesis, and report retrieval.
7. Human review and feedback.
8. Investigation progress events.
9. SSE delivery and reconnection.
10. Standard error responses.
11. Request validation.
12. Idempotency.
13. Correlation and tracing metadata.
14. API security boundaries.
15. Contract versioning.
16. API contract testing.

### 2.2 Out of scope

- Frontend page and component design — SPEC-009.
- Go business logic implementation.
- Python LangGraph implementation — SPEC-006.
- Evidence, hypothesis, and RCA data structures — SPEC-007.
- Observability provider query implementation — SPEC-010.
- Detailed authentication and authorization implementation — SPEC-011.
- Deployment configuration — SPEC-013.
- Database physical schema and migrations.

## 3. API Architecture

### 3.1 Architectural principles

1. Go is the only public backend API gateway.
2. Python AI Engine is an internal service.
3. Frontend clients must never call Python internal endpoints directly.
4. REST APIs are authoritative for persisted state.
5. SSE provides progress notifications, not authoritative business state.
6. Go owns incident and service domain APIs.
7. Python owns AI investigation execution and AI-generated data.
8. Internal communication uses HTTP/JSON initially.
9. API contracts must be independent of database implementation.
10. All APIs must validate input and return structured errors.

### 3.2 High-level communication diagram

```mermaid
flowchart TD
    A[Next.js Frontend] -->|REST / SSE| B[Go API Gateway]

    B -->|Domain Operations| C[(PostgreSQL - sentinel_app)]
    B -->|Dispatch / Read Facade / Lifecycle| D[Python AI Engine]

    D -->|Incident & Service Context| B
    D -->|Progress Events| B
    D -->|Telemetry Queries (SPEC-005 ADR-001)| F[Grafana LGTM]
    D -->|AI Data & Event Persistence| E[(PostgreSQL - sentinel_ai / sentinel_checkpoints)]

    D -->|Model Requests| G[Ollama / LM Studio / Compatible API]

    B -->|SSE| A
```

### 3.3 API ownership

| API category | Owner | Consumer |
|---|---|---|
| Public incident API | Go | Frontend |
| Public service API | Go | Frontend |
| Public investigation API | Go | Frontend |
| Public evidence API | Go facade | Frontend |
| Public hypothesis API | Go facade | Frontend |
| Public RCA API | Go facade | Frontend |
| Public review & feedback API | Go facade | Frontend |
| Public provider/model config & test API | Go (proxies connectivity test to Python) | Frontend |
| Public evaluation & audit API | Go facade | Frontend |
| Investigation dispatch & internal read API | Python | Go |
| Incident & service context API | Go | Python |
| Progress ingestion & lifecycle callback API | Go | Python |
| Telemetry provider adapters (SPEC-005 ADR-001) | Python | Internal AI Engine |
| Model integration | Python | Model provider |

The Go facade may retrieve AI-owned data through authorized Python internal read APIs. It must not bypass Python ownership by directly querying or modifying Python-owned tables.

## 4. API Standards

### 4.1 Protocol

- HTTP/1.1 or HTTP/2.
- JSON request and response bodies.
- UTF-8 encoding.
- HTTPS outside trusted local development environments.
- SSE for investigation progress.

### 4.2 Public API base path

All public API endpoints must use:

`/api/v1`

Example:

`http://localhost:8080/api/v1/incidents`

### 4.3 Internal API base paths

Go-to-Python:

`/internal/v1`

Python-to-Go:

`/internal/v1`

The two services expose separate internal API surfaces under their respective service hosts.

Example:

- Go backend: `http://sentinel-api:8080/internal/v1`
- Python AI Engine: `http://sentinel-ai:8000/internal/v1`

These are illustrative container service addresses. Runtime configuration must determine the actual addresses.

### 4.4 HTTP methods

| Method | Purpose |
|---|---|
| GET | Retrieve resources |
| POST | Create resources or initiate actions |
| PATCH | Partially update resources |
| DELETE | Delete resources only where explicitly supported |

The initial MVP should avoid destructive DELETE operations for investigation history and RCA records.

### 4.5 Content types

JSON APIs:

`application/json`

SSE:

`text/event-stream`

The server must reject unsupported request content types for endpoints that require JSON.

### 4.6 Common headers

| Header | Direction | Purpose |
|---|---|---|
| Authorization | Client → Go | Public authentication credentials |
| X-Internal-Token | Go ↔ Python | Internal service-to-service authentication (SPEC-005 ADR-002) |
| Content-Type | Both | Request body format |
| Accept | Client → Go | Expected response format (e.g., `application/json`, `text/markdown`) |
| X-Request-ID | Both | Individual request correlation |
| X-Correlation-ID | Both | End-to-end operation correlation |
| Idempotency-Key | Client → Go | Duplicate action prevention |
| Last-Event-ID | Client → Go | SSE reconnection |
| If-Match | Client → Go | Optimistic concurrency control |
| Traceparent | Both | Distributed trace propagation where supported |

The backend must generate a request ID if one is not supplied.

Correlation IDs must be propagated between Go and Python.

Public and internal authentication mechanisms must be distinct.

## 5. Common Response Structure

### 5.1 Successful responses

Resource responses should return the resource directly or through a consistent data envelope.

Recommended standard envelope:

```json
{
  "data": {
    "id": "uuid",
    "status": "open"
  },
  "meta": {
    "request_id": "uuid",
    "correlation_id": "uuid"
  }
}
```

### 5.2 Collection responses

```json
{
  "data": [],
  "pagination": {
    "limit": 20,
    "next_cursor": null,
    "has_more": false
  },
  "meta": {
    "request_id": "uuid",
    "correlation_id": "uuid"
  }
}
```

### 5.3 Response rules

- `data` contains the resource or collection.
- `pagination` is present for paginated collection responses.
- `meta` contains request-level metadata.
- Empty collections return an empty array.
- Missing resources return an appropriate HTTP error.
- Internal implementation details must not be exposed.

## 6. Standard Error Contract

### 6.1 Error response

All public and internal APIs must use a consistent error structure.

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request contains invalid fields.",
    "details": [
      {
        "field": "severity",
        "code": "invalid_enum",
        "message": "Unsupported severity value."
      }
    ],
    "retryable": false
  },
  "meta": {
    "request_id": "uuid",
    "correlation_id": "uuid"
  }
}
```

### 6.2 Error fields

| Field | Required | Description |
|---|---|---|
| code | Yes | Stable machine-readable error code |
| message | Yes | Human-readable explanation |
| details | No | Field-level or operation-level details |
| retryable | Yes | Whether retry may succeed |
| request_id | Yes in metadata | Request identifier |
| correlation_id | Recommended | End-to-end operation identifier |

### 6.3 HTTP status mapping

| Status | Meaning | Example |
|---|---|---|
| 200 | Successful retrieval or update | Incident retrieved |
| 201 | Resource created | Incident created |
| 202 | Accepted for asynchronous processing | Investigation queued |
| 204 | Successful operation without response body | Supported no-content operation |
| 400 | Invalid request | Malformed JSON |
| 401 | Unauthenticated | Missing credentials |
| 403 | Unauthorized | Insufficient permission |
| 404 | Resource not found | Unknown incident ID |
| 409 | State conflict | Investigation cannot be resumed or max review cycles reached |
| 412 | Precondition failed | `If-Match` ETag mismatch on mutable resource update |
| 413 | Payload too large | Request exceeds configured limit |
| 415 | Unsupported media type | Unsupported content type |
| 422 | Semantically invalid request | Invalid lifecycle transition |
| 428 | Precondition required | Missing required `If-Match` header where enforced |
| 429 | Rate limit exceeded | Too many requests |
| 500 | Internal server error | Unexpected application failure |
| 502 | Upstream service failure | Invalid upstream response |
| 503 | Service unavailable | AI Engine unavailable |
| 504 | Upstream timeout | Internal request timeout |

### 6.4 Error rules

- Error codes must remain stable across compatible API versions.
- Error messages must not expose stack traces, credentials, SQL, or internal secrets.
- Retryable errors must be distinguishable from permanent validation errors.
- Clients must not infer success from an HTTP connection closing.
- Error responses must include request correlation metadata.

## 7. Public REST API

All public endpoints are exposed by Go.

### 7.1 Incident APIs

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/incidents` | Create incident |
| GET | `/api/v1/incidents` | List incidents |
| GET | `/api/v1/incidents/{incident_id}` | Retrieve incident |
| PATCH | `/api/v1/incidents/{incident_id}` | Update incident |

#### Create incident

`POST /api/v1/incidents`

Example request:

```json
{
  "title": "Payment service elevated latency",
  "description": "Users are experiencing delayed payment responses.",
  "severity": "high",
  "time_window": {
    "start_time": "2026-12-08T10:00:00Z",
    "end_time": "2026-12-08T10:30:00Z"
  },
  "affected_services": [
    "payment-service"
  ],
  "tags": [
    "latency"
  ]
}
```

Requirements:

- Title is required.
- Severity must use a supported SPEC-002 value (`critical`, `high`, `medium`, `low`).
- `affected_services` may be empty (zero-service incidents are permitted per SPEC-003 UC-005); non-empty service references must resolve.
- `time_window` must be valid (`end_time > start_time` in UTC).
- The backend must assign `incident_id`.
- Initial lifecycle status must be `open` per SPEC-002.

Expected response: `201 Created`.

#### List incidents

`GET /api/v1/incidents`

Supported query parameters:

- `status`
- `severity`
- `service`
- `from`
- `to`
- `limit`
- `cursor`
- `sort` (e.g., `-created_at`, `created_at`, `-updated_at`)

The API must validate filters and use bounded pagination.

#### Retrieve incident

`GET /api/v1/incidents/{incident_id}`

Returns the incident domain record and relevant service references.

#### Update incident

`PATCH /api/v1/incidents/{incident_id}`

Only explicitly permitted incident fields (`title`, `description`, `severity`, `status`, `affected_services`, `tags`) may be changed.

Lifecycle transitions (`open -> investigating -> resolved -> closed`, plus `resolved -> open`) must follow SPEC-002. Invalid transitions must return `422 Unprocessable Entity` or `409 Conflict`. Clients must not directly assign invalid lifecycle states.

### 7.2 Service APIs

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/services` | Register service |
| GET | `/api/v1/services` | List services |
| GET | `/api/v1/services/{service_id}` | Retrieve service |
| PATCH | `/api/v1/services/{service_id}` | Update service |

Service records must support the metadata required to correlate incidents with telemetry resources.

The exact service domain model remains governed by SPEC-004.

### 7.3 Investigation APIs

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/incidents/{incident_id}/investigations` | Create and queue investigation |
| GET | `/api/v1/incidents/{incident_id}/investigations` | List incident investigations |
| GET | `/api/v1/investigations/{investigation_id}` | Retrieve investigation summary |
| GET | `/api/v1/investigations/{investigation_id}/events` | Subscribe to progress through SSE |
| GET | `/api/v1/investigations/{investigation_id}/evidence` | List investigation evidence |
| GET | `/api/v1/investigations/{investigation_id}/hypotheses` | List hypotheses |
| GET | `/api/v1/investigations/{investigation_id}/report` | Retrieve latest RCA report (`application/json` or `text/markdown`) |
| GET | `/api/v1/investigations/{investigation_id}/report/markdown` | Export latest RCA report as Markdown (FR-163) |
| GET | `/api/v1/investigations/{investigation_id}/reports` | List report versions |
| GET | `/api/v1/investigations/{investigation_id}/reports/{report_id}` | Retrieve specific report version |
| POST | `/api/v1/investigations/{investigation_id}/resume` | Resume paused, failed, or cancelled investigation |
| POST | `/api/v1/investigations/{investigation_id}/cancel` | Cancel investigation |
| POST | `/api/v1/investigations/{investigation_id}/review` | Submit human review |
| POST | `/api/v1/investigations/{investigation_id}/feedback` | Submit investigation feedback |

#### Create investigation

`POST /api/v1/incidents/{incident_id}/investigations`

Example request:

```json
{
  "time_window": {
    "start_time": "2026-12-08T10:00:00Z",
    "end_time": "2026-12-08T10:30:00Z"
  },
  "affected_services": [
    "payment-service"
  ],
  "investigation_options": {
    "include_logs": true,
    "include_metrics": true,
    "include_traces": true,
    "include_deployments": true
  }
}
```

Requirements:

- Incident must exist.
- Incident must be eligible for investigation (active duplicate investigation returns `409 Conflict`).
- `time_window` and `affected_services` are optional on creation and inherit from the parent incident if omitted; zero-service investigations are permitted.
- Execution limits must be enforced by the backend and AI Engine.
- The request must not expose internal LangGraph configuration.

Expected response: `202 Accepted`.

Example:

```json
{
  "data": {
    "investigation_id": "inv-2026-001",
    "incident_id": "inc-2026-001",
    "status": "queued"
  },
  "meta": {
    "request_id": "uuid",
    "correlation_id": "uuid"
  }
}
```

The response indicates that the request was accepted, not that the investigation has completed.

#### Retrieve investigation

`GET /api/v1/investigations/{investigation_id}`

Returns:

- Investigation ID.
- Incident ID.
- Current status.
- Current stage.
- Iteration count.
- Evidence count.
- Hypothesis count.
- Latest report reference.
- Start and update timestamps.
- Relevant limitations.

The response must conform to the investigation summary contract from SPEC-007.

#### List evidence

`GET /api/v1/investigations/{investigation_id}/evidence`

Supported filters:

- `source_type`
- `provider`
- `service`
- `from`
- `to`
- `limit`
- `cursor`

The API must not return unbounded raw telemetry payloads.

Payload access, if supported, must use a separately authorized bounded operation.

#### List hypotheses

`GET /api/v1/investigations/{investigation_id}/hypotheses`

Supported filters:

- `status`
- `version`
- `limit`
- `cursor`

The response must preserve evidence references and hypothesis evaluation metadata.

#### Retrieve latest RCA report

`GET /api/v1/investigations/{investigation_id}/report`

Returns the latest report available for the investigation (`application/json` by default, or `text/markdown` when `Accept: text/markdown` is requested).

`GET /api/v1/investigations/{investigation_id}/report/markdown` exports the latest report as `text/markdown` (FR-163).

If no report exists, return `404 Not Found` with a stable error code.

#### List report versions

`GET /api/v1/investigations/{investigation_id}/reports`

Returns historical report metadata and version identifiers.

A separate report-version retrieval operation must be supported:

`GET /api/v1/investigations/{investigation_id}/reports/{report_id}`

This operation returns the exact report version identified by `report_id`.

### 7.4 Resume investigation

`POST /api/v1/investigations/{investigation_id}/resume`

Example request:

```json
{
  "reason": "Resuming interrupted investigation from durable checkpoint",
  "review_id": null
}
```

Requirements:

- Investigation must be in a resumable state (`paused`, `failed`, or `cancelled` via explicit user action per SPEC-003 BR-013).
- A valid checkpoint must exist where required.
- Review-driven resumption is triggered automatically by `POST .../review` with `needs_more_investigation`; `/resume` is used for interrupted/paused/failed/cancelled recovery.
- The backend must prevent duplicate resume operations (`409 Conflict`).
- The operation must preserve prior report versions.

Expected response: `202 Accepted`.

### 7.5 Cancel investigation

`POST /api/v1/investigations/{investigation_id}/cancel`

Example request:

```json
{
  "reason": "Investigation no longer required"
}
```

Requirements:

- Only eligible investigation states may be cancelled.
- Cancellation must be idempotent.
- The backend must propagate cancellation to the Python AI Engine.
- Completed evidence and execution metadata must be preserved.
- Cancellation must not be reported as failure.

Expected response: `202 Accepted` when cancellation is being processed, or `200 OK` when already cancelled.

### 7.6 Human review

`POST /api/v1/investigations/{investigation_id}/review`

Example request:

```json
{
  "report_id": "rep-inv-2026-001-v1",
  "report_version": 1,
  "decision": "needs_more_investigation",
  "comments": "Please verify database connection pool utilization.",
  "additional_questions": [
    "Check database connection pool utilization during peak traffic."
  ],
  "idempotency_key": "rev-inv-2026-001-v1-001"
}
```

Supported decisions (aligned with SPEC-004 and SPEC-007):

- `accepted`
- `rejected`
- `needs_more_investigation`

Requirements:

- The report must exist.
- The specified `report_version` must match the latest active report version (stale version returns `409 Conflict`).
- The investigation must be in `waiting_for_review` state.
- If `decision == "needs_more_investigation"` and `review_cycles_used >= max_review_cycles` (`3`), return `409 Conflict` (`review_cycles_exhausted`).
- Reviewer identity must be established by backend authentication.
- Duplicate review submissions must be prevented via `idempotency_key`.
- Review decisions must be persisted before triggering subsequent workflow actions; `needs_more_investigation` automatically queues bounded resumption to produce report `v+1`.

Accepting or rejecting a report must not modify the report contents.

### 7.7 Investigation feedback

`POST /api/v1/investigations/{investigation_id}/feedback`

Feedback may include:

- Incorrect hypothesis.
- Missing evidence.
- Incorrect service correlation.
- Inaccurate RCA explanation.
- Useful recommendation.
- General investigation feedback.

Example:

```json
{
  "report_id": "rep-inv-2026-001-v1",
  "report_version": 1,
  "category": "incorrect_hypothesis",
  "rating": "negative",
  "comments": "The proposed root cause does not match the observed deployment timeline."
}
```

Feedback is an evaluation input, not an automatic instruction to modify a completed report.

### 7.8 API response ownership

The public API must return consistent resource representations regardless of internal storage ownership.

Go must obtain AI-owned resources through authorized internal interfaces.

The frontend must not be required to combine responses from Go and Python to render an investigation.

### 7.9 Integrations, evaluations, and audit APIs

To support `UC-002`, `UC-003`, `UC-017`, `FR-176`, and `OPS-003`:

| Method | Endpoint | Purpose |
|---|---|---|
| GET / POST / PATCH | `/api/v1/integrations/observability` | Configure Grafana LGTM providers (secrets masked on read) |
| POST | `/api/v1/integrations/observability/{provider_id}/test` | Test LGTM connectivity (proxied to Python `src/providers/`) |
| GET / POST / PATCH | `/api/v1/integrations/models` | Configure LLM providers (API keys masked on read) |
| POST | `/api/v1/integrations/models/{provider_id}/test` | Test LLM provider connectivity |
| GET / POST | `/api/v1/evaluations/runs` | List and trigger synthetic evaluation runs |
| GET | `/api/v1/evaluations/scenarios` | List synthetic evaluation scenarios |
| GET | `/api/v1/audit-events` | Query immutable audit events |
| GET | `/api/v1/metrics` | Retrieve operational metrics summary |

## 8. Internal Go-to-Python APIs

### 8.1 Purpose

The Go backend communicates with Python to dispatch and manage AI investigations.

These APIs are private service interfaces and must not be exposed to browsers or external clients.

### 8.2 Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/internal/v1/investigations` | Accept investigation execution request |
| GET | `/internal/v1/investigations/{investigation_id}` | Retrieve AI execution status and summary |
| GET | `/internal/v1/investigations/{investigation_id}/evidence` | Retrieve normalized evidence items (Go facade) |
| GET | `/internal/v1/investigations/{investigation_id}/hypotheses` | Retrieve hypotheses (Go facade) |
| GET | `/internal/v1/investigations/{investigation_id}/report` | Retrieve latest RCA report (Go facade) |
| GET | `/internal/v1/investigations/{investigation_id}/reports` | List RCA report versions (Go facade) |
| GET | `/internal/v1/investigations/{investigation_id}/reports/{report_id}` | Retrieve specific RCA report version (Go facade) |
| GET | `/internal/v1/investigations/{investigation_id}/events` | Replay persisted events (`since_seq` for `Last-Event-ID`) |
| POST | `/internal/v1/investigations/{investigation_id}/resume` | Resume graph execution from checkpoint |
| POST | `/internal/v1/investigations/{investigation_id}/cancel` | Cancel graph execution |
| POST | `/internal/v1/investigations/{investigation_id}/review` | Submit human review decision |
| POST | `/internal/v1/investigations/{investigation_id}/feedback` | Submit investigation feedback |
| POST | `/internal/v1/integrations/observability/test` | Test LGTM provider connectivity |
| POST | `/internal/v1/integrations/models/test` | Test LLM provider connectivity |
| GET / POST | `/internal/v1/evaluations/runs` | List and trigger synthetic evaluation runs |
| GET | `/internal/v1/evaluations/scenarios` | List synthetic evaluation scenarios |
| GET | `/internal/v1/audit-events` | Query AI-owned audit events |
| GET | `/internal/v1/health` | Liveness |
| GET | `/internal/v1/ready` | Readiness |

### 8.3 Investigation dispatch

`POST /internal/v1/investigations`

Example request:

```json
{
  "investigation_id": "inv-2026-001",
  "incident_id": "inc-2026-001",
  "correlation_id": "uuid",
  "idempotency_key": "disp-inv-2026-001",
  "incident": {
    "incident_id": "inc-2026-001",
    "title": "Payment service elevated latency",
    "description": "Elevated response latency observed.",
    "severity": "high",
    "affected_services": [
      "payment-service"
    ],
    "time_window": {
      "start_time": "2026-12-08T10:00:00Z",
      "end_time": "2026-12-08T10:30:00Z"
    }
  },
  "execution_limits": {
    "max_iterations": 5,
    "max_tool_calls": 20,
    "max_duration_seconds": 600
  },
  "model_configuration_reference": "default-local-model"
}
```

Requirements:

- Go supplies validated incident context.
- Python validates the request independently.
- Python must not trust arbitrary execution limits.
- Python applies its own maximum safety limits.
- Dispatch must be idempotent by `investigation_id`: identical repeated dispatch returns `202 Accepted` (idempotent acknowledgement) without creating a duplicate graph execution; conflicting payload for the same `investigation_id` returns `409 Conflict`.
- Python must persist its initial execution state before acknowledging successful acceptance.

Expected response: `202 Accepted`.

```json
{
  "data": {
    "investigation_id": "inv-2026-001",
    "status": "queued",
    "accepted_at": "2026-12-08T10:00:00Z"
  }
}
```

### 8.4 Execution status

`GET /internal/v1/investigations/{investigation_id}`

Returns Python execution status and relevant workflow metadata.

It must not expose unrestricted checkpoint contents.

### 8.5 Resume

`POST /internal/v1/investigations/{investigation_id}/resume`

The request must include the authorized resume context and review reference when applicable.

The Python service must validate its checkpoint and execution state before resuming.

### 8.6 Cancel

`POST /internal/v1/investigations/{investigation_id}/cancel`

The operation must be idempotent and initiate cooperative cancellation.

### 8.7 Internal health

`GET /internal/v1/health`

Returns process liveness.

`GET /internal/v1/ready`

Returns readiness, including required dependency availability.

Liveness and readiness must remain distinct.

## 9. Internal Python-to-Go APIs

### 9.1 Purpose

Python requires controlled access to incident context, service metadata, and lifecycle/progress notification APIs exposed by Go. Per `SPEC-005 ADR-001`, Python owns the read-only Grafana LGTM provider adapters (`Loki`, `Prometheus`, `Tempo`) and executes bounded telemetry queries directly using Go-managed service/provider metadata.

### 9.2 Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/internal/v1/incidents/{incident_id}/context` | Retrieve validated incident context |
| GET | `/internal/v1/services/{service_id}/context` | Retrieve service metadata and telemetry identifiers |
| POST | `/internal/v1/investigations/{investigation_id}/events` | Push persisted progress event notification to Go SSE hub |
| POST | `/internal/v1/investigations/{investigation_id}/status` | Report execution lifecycle update |

### 9.3 Incident context

`GET /internal/v1/incidents/{incident_id}/context`

Returns the minimum validated context required by the AI Engine.

The response must not expose unrelated domain data or secrets.

### 9.4 Service context

`GET /internal/v1/services/{service_id}/context`

Returns service identity, environment, telemetry identifiers, and relevant dependency metadata.

### 9.5 Telemetry adapter constraints (Python `src/providers/`)

All telemetry queries executed by Python adapters must:

- Validate service and `time_window` scope.
- Enforce provider-specific query limits (`max_evidence_items`, `snippet <= 2000` chars).
- Apply per-task timeouts (`10–60s`) and propagate cancellation.
- Return normalized `ProviderQueryResult` metadata (`EvidenceItem` + `ProviderError`).
- Preserve partial-result information and set `redacted = true` on sanitized items.
- Distinguish empty successful results (`status = "empty"` / `[]`) from provider failures (`ProviderError`).
- Prevent unrestricted query execution (no arbitrary LogQL/PromQL/SQL injection).

### 9.6 Progress event submission

`POST /internal/v1/investigations/{investigation_id}/events`

Python persists each `InvestigationEvent` with a monotonic `sequence_id` in `sentinel_ai.investigation_events` (`SPEC-004 §4.14`, `SPEC-005 §12.2`) *before* pushing the event notification to Go for live SSE fan-out.

### 9.7 Lifecycle updates

`POST /internal/v1/investigations/{investigation_id}/status`

Python reports AI execution state transitions.

Go validates the transition against the authoritative investigation lifecycle and reconciles the update with the current domain state.

Python must not independently change Go-owned incident lifecycle fields.

## 10. Investigation Dispatch Reliability

### 10.1 Durable dispatch

The system must prevent a situation where Go records an investigation request but loses the dispatch to Python.

Go must use a durable dispatch mechanism, such as a transactional outbox or equivalent.

The mechanism must ensure:

1. The investigation request is persisted.
2. The dispatch intent is persisted with it.
3. A dispatcher attempts delivery.
4. Failed dispatches can be retried.
5. Python acknowledges accepted execution.
6. The dispatch record is marked delivered only after successful acknowledgement.

### 10.2 Idempotency

The `investigation_id` must serve as the logical idempotency identity for initial dispatch.

Identical retries return `202 Accepted`; conflicting duplicate requests that reuse an `investigation_id` with materially different input must return `409 Conflict`.

A retry must not create a second independent graph execution.

### 10.3 Failure behavior

If Python is unavailable:

- Go must preserve the investigation request.
- The dispatch must remain retryable.
- The public API must not claim that execution has started.
- The investigation may remain `queued`.
- The failure must be observable.
- If the outbox retry budget or investigation dispatch deadline is exceeded, Go reconciles the investigation to `failed` with a `dispatch_timeout` reason and emits an audit record.

### 10.4 Retry policy

- Use bounded exponential backoff (e.g., initial 1s, max 30s, max 10 attempts or dispatch deadline).
- Distinguish transient (`502`, `503`, `504`, network error) and permanent (`400`, `409`, `422`) errors.
- Respect investigation deadlines.
- Preserve dispatch attempts.
- Avoid infinite retry loops.

## 11. Server-Sent Events (SSE)

### 11.1 Purpose

SSE delivers live investigation progress to the frontend.

The frontend subscribes to Go, not Python.

### 11.2 Endpoint

`GET /api/v1/investigations/{investigation_id}/events`

Response content type:

`text/event-stream`

### 11.3 Event format

Each event must follow the SSE format, with `id:` set to the monotonic integer `sequence_id`.

Example:

```text
id: 1024
event: investigator_completed
data: {"event_id":"uuid","event_version":"1.0","investigation_id":"inv-2026-001","correlation_id":"uuid","sequence_id":1024,"timestamp":"2026-12-08T10:15:00Z","type":"investigator_completed","data":{"task_id":"task-001","provider":"loki","evidence_count":5}}

```

### 11.4 Standard event envelope

```json
{
  "event_id": "uuid",
  "event_version": "1.0",
  "investigation_id": "inv-2026-001",
  "correlation_id": "uuid",
  "sequence_id": 1024,
  "timestamp": "2026-12-08T10:15:00Z",
  "type": "investigator_completed",
  "data": {
    "task_id": "task-001",
    "provider": "loki",
    "evidence_count": 5
  }
}
```

### 11.5 Event types

Canonical event names (aligned with SPEC-002 §11.2 & SPEC-006 §21.1):

| Event | Meaning |
|---|---|
| investigation_created | Investigation record created |
| investigation_queued | Investigation accepted and queued |
| investigation_started | AI execution started |
| plan_created | Investigation plan created |
| investigator_started | Investigator task started |
| investigator_completed | Investigator task completed |
| evidence_collected | New evidence collected |
| hypothesis_generated | Candidate hypothesis generated |
| hypothesis_evaluated | Hypothesis evaluated |
| additional_evidence_required | Workflow requested more evidence |
| report_generated | RCA report generated |
| review_requested | Human review required |
| investigation_resumed | Investigation resumed |
| investigation_cancelled | Investigation cancelled |
| investigation_failed | Investigation failed |
| investigation_completed | Investigation completed (including inconclusive outcome) |
| resync_required | Event retention gap detected; client must re-fetch via REST |

### 11.6 Event payload rules

- Event payloads must be bounded.
- Large evidence payloads must not be sent through SSE.
- Events must contain identifiers that allow clients to retrieve full resources through REST.
- Sensitive telemetry must not be exposed in event data.
- Event names must remain stable within a compatible event version.
- Unknown event types must be safely ignored by clients that do not support them.

### 11.7 Reconnection

The server must support the `Last-Event-ID` header.

Requirements:

- Events must have an ordered integer `sequence_id` identifier within an investigation stream.
- On reconnect, Go queries Python `GET /internal/v1/investigations/{investigation_id}/events?since_seq={Last-Event-ID}` and replays retained events before streaming live events (`SPEC-005 §12.4`).
- Duplicate event delivery must be tolerated.
- If the requested event history is no longer available, the server must emit a `resync_required` event (`data: {"reason": "retention_expired", "latest_sequence_id": <int>}`) and close or prompt REST re-fetch.
- The client must retrieve the latest investigation state through REST after resynchronization.

SSE must not be treated as a durable message queue.

### 11.8 Heartbeats

The server should send periodic SSE comments to keep idle connections alive.

Example:

```text
: heartbeat

```

Heartbeat messages are not business events.

### 11.9 Connection lifecycle

- Support normal browser reconnection behavior.
- Close streams after terminal investigation states once pending events are delivered.
- Handle client disconnects without cancelling the investigation.
- Avoid holding unnecessary database connections for the lifetime of an SSE connection.
- Enforce configurable connection and idle time limits (default heartbeat every 15s, max connection lifetime 30m).
- Respect authorization when a stream reconnects (clients should use `fetch`-based SSE with `Authorization` headers or `HttpOnly` session cookies since native `EventSource` cannot send custom headers; unauthenticated/unauthorized requests return `401`/`403`).

### 11.10 Event persistence

Events required for replay are persisted in Python's `sentinel_ai.investigation_events` table (`SPEC-004 §4.14`, `SPEC-005 §12.2`).

## 12. Pagination, Filtering and Sorting

### 12.1 Pagination

Collection endpoints must use bounded cursor-based pagination.

Recommended parameters:

- `limit`
- `cursor`

Default limit: 20.

Maximum initial limit: 100.

The server must validate requested limits.

### 12.2 Cursor behavior

- Cursors must be opaque.
- Clients must not construct or modify cursors.
- Invalid cursors must return a validation error.
- Cursor pagination must use stable ordering.
- Repeated requests with the same cursor should not unexpectedly skip records.

### 12.3 Filtering

Each endpoint must document supported filters.

Unsupported filter parameters must be rejected or explicitly ignored according to the published contract. The initial implementation should prefer rejection to avoid silently misleading results.

### 12.4 Sorting

Sorting must use an explicit allowlist of supported fields with optional `-` prefix for descending order (e.g., `-created_at`, `created_at`, `-severity`).

The server must define default ordering (`-created_at`) and stable tie-breaking (`id`).

## 13. Idempotency and Concurrency

### 13.1 Idempotency requirements

The following operations require idempotency protection:

- Investigation creation.
- Investigation dispatch.
- Investigation resume.
- Investigation cancellation.
- Human review submission.
- Progress event submission.

### 13.2 Idempotency-Key

For applicable public POST operations, clients must supply an `Idempotency-Key`.

The backend must:

- Scope keys to the authenticated principal and operation.
- Retain keys for a configurable period.
- Return the original result for a valid duplicate request.
- Reject reuse of the same key with a materially different request body with `409 Conflict`.
- Avoid duplicate domain records or workflow executions.

### 13.3 Optimistic concurrency

Updates to mutable resources should support an explicit concurrency mechanism.

The initial implementation should evaluate ETag and `If-Match` for incident updates and other mutable resources.

A stale update must not silently overwrite a newer version.

### 13.4 Duplicate event handling

Event producers and consumers must tolerate retries and duplicate delivery.

The event ID and sequence must allow consumers to detect duplicates.

## 14. Authentication and Internal Service Security

### 14.1 Public API

The Go backend is responsible for public authentication and authorization.

The API must not rely on frontend-only authorization.

### 14.2 Internal API

Internal service endpoints must not be publicly exposed.

Requirements:

- Authenticate Go-to-Python requests.
- Authenticate Python-to-Go requests.
- Authorize each internal operation.
- Validate investigation and task ownership.
- Restrict internal endpoint network exposure.
- Protect sensitive payloads in transit.
- Avoid logging internal credentials.

The exact authentication and authorization mechanism is defined in SPEC-011.

### 14.3 Service identity

Internal requests must identify the calling service.

A service must not be able to impersonate an external user by supplying arbitrary reviewer identity fields.

### 14.4 Request limits

All endpoints must define and enforce concrete limits:

- Request body size: max `1 MiB` (`1048576` bytes); oversized payloads return `413 Payload Too Large`.
- Query parameter size: max `4 KiB`; pagination `limit` default `20`, max `100`.
- Concurrent SSE connections: configurable per-principal cap (default `10`).
- Request duration: internal HTTP RPC timeout `30s` (dispatch/status/read), telemetry provider task timeout `10–60s`.
- Rate limits where applicable (`429 Too Many Requests`).

### 14.5 Input validation

- Validate path parameters.
- Validate query parameters.
- Validate JSON bodies.
- Reject unsupported enum values.
- Validate time ranges.
- Validate resource ownership.
- Reject malformed or oversized requests.

## 15. Timeouts and Failure Semantics

### 15.1 Timeout behavior

Every internal request must have an explicit timeout.

The timeout must account for the operation being performed.

Long-running investigations must be asynchronous and must not occupy an HTTP request until completion.

### 15.2 Client disconnects

A browser disconnect must not cancel an investigation.

An SSE disconnect must not cancel an investigation.

Cancellation must require an explicit authorized API operation.

### 15.3 Partial failures

If one internal dependency fails:

- Return a structured error or partial result as appropriate.
- Preserve successful results.
- Distinguish provider failures from empty results.
- Avoid converting upstream failure into successful empty data.

### 15.4 Upstream errors

Go must normalize Python and telemetry provider errors before exposing them publicly.

Internal stack traces and provider credentials must not be returned to clients.

## 16. Health and Readiness APIs

### 16.1 Go backend

- `GET /health` — process liveness.
- `GET /ready` — readiness of required dependencies.

### 16.2 Python AI Engine

- `GET /internal/v1/health` — process liveness.
- `GET /internal/v1/ready` — readiness of required dependencies.

### 16.3 Health response

Example:

```json
{
  "status": "ready",
  "version": "0.1.0",
  "timestamp": "2026-12-08T10:00:00Z",
  "checks": {
    "database": "healthy",
    "checkpoint_store": "healthy",
    "model_provider": "degraded"
  }
}
```

`/health` and `/ready` are unauthenticated infrastructure liveness/readiness probes. A model provider being unavailable must not necessarily make the AI Engine process unready if the engine can still accept and queue work.

Health endpoints must not disclose secrets or detailed infrastructure configuration.

## 17. API Versioning and Compatibility

### 17.1 Public versioning

Public APIs use URL-based versioning:

`/api/v1`

### 17.2 Internal versioning

Internal APIs use:

`/internal/v1`

### 17.3 Compatibility rules

- Additive optional fields may be introduced in compatible versions.
- Existing field semantics must not change silently.
- Removing required fields requires a breaking version.
- Enum expansion must be assessed for older clients.
- Event payload versions must be explicit.
- Contract changes must update OpenAPI and relevant JSON Schemas.
- Breaking changes require an ADR or approved specification revision.

### 17.4 Deprecation

Deprecated endpoints must be documented with:

- Deprecation date.
- Replacement endpoint.
- Migration guidance.
- Planned removal version.

No endpoint may be removed without an explicit compatibility decision.

## 18. OpenAPI and Event Schema Organization

The implementation must maintain machine-readable API definitions.

Recommended structure:

```text
contracts/
├── openapi/
│   ├── public-api.yaml
│   ├── go-to-python-internal-api.yaml
│   └── python-to-go-internal-api.yaml
│
├── schemas/
│   ├── common/
│   ├── evidence/
│   ├── investigation/
│   ├── hypothesis/
│   ├── rca/
│   ├── review/
│   ├── audit/
│   ├── evaluation/
│   └── events/
│       ├── investigation-event.schema.json
│       └── resync-required.schema.json
│
└── examples/
```

### 18.1 OpenAPI standard

Use OpenAPI 3.1.x.

OpenAPI documents must:

- Define every public endpoint.
- Define internal endpoints separately.
- Define request and response structures.
- Define status codes.
- Define standard errors.
- Reference shared SPEC-007 schemas where appropriate.
- Define authentication requirements.
- Define pagination and filtering.
- Include realistic synthetic examples.
- Document asynchronous operations.

### 18.2 Event schema standard

Event schemas must use JSON Schema Draft 2020-12.

Each event type must define:

- Event name.
- Event version.
- Required envelope fields.
- Event-specific data.
- Payload size constraints.
- Example payload.
- Compatibility requirements.

### 18.3 Source of truth

- OpenAPI is the machine-readable authority for HTTP APIs.
- Event JSON Schemas are the machine-readable authority for event payloads.
- SPEC-007 remains the authority for shared evidence, hypothesis, and RCA semantics.
- This document defines the intended API behavior and business semantics.

If the specification, OpenAPI, or event schemas conflict, implementation must stop until the discrepancy is resolved.

## 19. Testing Requirements

### 19.1 Public API tests

- Incident creation and retrieval.
- Incident validation.
- Service registration and retrieval.
- Investigation creation.
- Investigation listing.
- Evidence retrieval.
- Hypothesis retrieval.
- RCA report retrieval.
- Review submission.
- Resume and cancellation.
- Pagination and filtering.
- Authorization and ownership checks.

### 19.2 Internal API tests

- Go-to-Python dispatch.
- Duplicate dispatch prevention.
- Python-to-Go evidence retrieval.
- Service context retrieval.
- Progress event ingestion.
- Lifecycle update validation.
- Internal authentication.
- Timeout and retry behavior.
- Upstream error normalization.

### 19.3 SSE tests

- Initial connection.
- Event delivery.
- Ordered sequence handling.
- Reconnection with `Last-Event-ID`.
- Duplicate event tolerance.
- Resynchronization after event retention expires.
- Heartbeats.
- Terminal state behavior.
- Client disconnect without investigation cancellation.
- Authorization on reconnect.

### 19.4 Reliability tests

- Python unavailable during dispatch.
- Go unavailable during progress submission.
- Database unavailable during event persistence.
- Duplicate HTTP requests.
- Duplicate internal events.
- Delayed upstream responses.
- Partial telemetry failures.
- Invalid internal payloads.
- Concurrent lifecycle operations.
- Stale resource updates.

### 19.5 Contract tests

- OpenAPI document validation.
- Event schema validation.
- JSON request and response fixtures.
- Go/Python shared contract compatibility.
- Error response compatibility.
- Unknown event type handling.
- API version compatibility.

## 20. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| API-AC-001 | All public APIs are exposed through Go | Architecture test |
| API-AC-002 | Python internal APIs are not exposed to frontend clients | Security test |
| API-AC-003 | Public endpoints use `/api/v1` | Contract test |
| API-AC-004 | Internal endpoints use `/internal/v1` | Contract test |
| API-AC-005 | Incident CRUD operations follow SPEC-002 lifecycle rules | Integration test |
| API-AC-006 | Investigation creation returns an asynchronous acceptance response | Integration test |
| API-AC-007 | Investigation dispatch is durable and retryable | Failure-injection test |
| API-AC-008 | Duplicate dispatch does not create duplicate graph executions | Idempotency test |
| API-AC-009 | Python executes telemetry queries via bounded read-only adapters (`SPEC-005 ADR-001`) using Go-validated service/incident context | Architecture test |
| API-AC-010 | Public evidence, hypothesis, and RCA responses follow SPEC-007 `snake_case` schemas | Contract test |
| API-AC-011 | Human review references an exact active `report_version` (stale version returns `409`; exhausted cycles return `409`) | Validation test |
| API-AC-012 | Cancellation does not mark an investigation as failed | Lifecycle test |
| API-AC-013 | SSE events use a structured versioned `snake_case` envelope | Event schema test |
| API-AC-014 | SSE reconnect supports `Last-Event-ID` via Python replay and enforces auth (`401`/`403`) | Integration test |
| API-AC-015 | Duplicate SSE event delivery is tolerated | Client integration test |
| API-AC-016 | REST remains authoritative for investigation state | Integration test |
| API-AC-017 | Client disconnect does not cancel investigation execution | Integration test |
| API-AC-018 | Standard error responses are used consistently | Contract test |
| API-AC-019 | Internal service requests authenticate service identity via `X-Internal-Token` | Security test |
| API-AC-020 | Request (`<= 1 MiB` -> `413`), media type (`415`), and pagination (`<= 100`) limits are enforced | Validation test |
| API-AC-021 | Pagination is bounded (`default=20, max=100`) and stable with deterministic tie-breaking | Integration test |
| API-AC-022 | OpenAPI definitions validate successfully | CI contract test |
| API-AC-023 | Event JSON Schemas validate successfully | CI schema test |
| API-AC-024 | Correlation IDs propagate across Go and Python | Distributed tracing test |
| API-AC-025 | Health and readiness endpoints have distinct semantics and include build version | Integration test |
| API-AC-026 | Concurrent lifecycle operations and `Idempotency-Key` conflicts return `409`/`412` without silent overwrites | Concurrency test |
| API-AC-027 | Upstream errors are normalized without leaking internal details | Security test |

## 21. Requirement Traceability

Every API and event requirement must map to:

- Parent requirements in SPEC-002.
- Use cases in SPEC-003.
- Domain entities in SPEC-004.
- Service boundaries in SPEC-005.
- Investigation operations in SPEC-006.
- Data structures in SPEC-007.
- OpenAPI operations or event schemas.
- Implementation components.
- Verification tests.

The traceability matrix must identify:

- API owner.
- API consumer.
- Authentication requirement.
- Persistence ownership.
- Error behavior.
- Idempotency requirement.
- Verification method.

## 22. Dependencies on Subsequent Specifications

| Specification | Dependency |
|---|---|
| SPEC-009: UI/UX and Frontend Architecture | Defines frontend usage of public APIs and SSE |
| SPEC-010: Observability Integration | Defines telemetry query semantics and provider-specific API behavior |
| SPEC-011: Security Architecture | Defines public and internal authentication, authorization, and data protection |
| SPEC-012: Testing and Evaluation Strategy | Defines contract and reliability testing standards |
| SPEC-013: Deployment and Development Environment | Defines service addresses, TLS, networking, and event retention configuration |
| SPEC-014: SentinelAI Internal Observability | Defines API and event operational metrics |

## 23. Open Design Decisions

| ID | Decision | Recommended initial direction |
|---|---|---|
| API-OD-001 | Public response envelope | Consistent `data`, `meta`, and `pagination` structure |
| API-OD-002 | Internal communication | HTTP/JSON |
| API-OD-003 | API specification | OpenAPI 3.1.x |
| API-OD-004 | Event schema | JSON Schema Draft 2020-12 |
| API-OD-005 | SSE event retention | Durable, configurable event retention |
| API-OD-006 | Idempotency storage | Go-owned persistence for public operations and dispatch |
| API-OD-007 | Concurrency control | ETag/If-Match where appropriate |
| API-OD-008 | Internal authentication | Service identity with an approved secure mechanism |
| API-OD-009 | AI-owned data access | Go facade through Python internal read APIs |
| API-OD-010 | Event ingestion reliability | Persist or durably record progress events before delivery |

These decisions must be reviewed and confirmed before implementation. Material changes require an ADR.

## 24. Change History

| Version | Date | Changes |
|---|---|---|
| 1.0 | 2026-12-08 | Initial public REST, internal API, SSE, and event contract specification |
| 1.1 | 2026-12-08 | Resolved SPEC-008-review.md findings: standardized `snake_case` JSON contracts (`SPEC-007 v1.1`), added Go-to-Python internal read/review/replay/eval endpoints, removed misplaced `POST /internal/v1/events`, aligned LGTM adapter ownership (`SPEC-005 ADR-001`), standardized `needs_more_investigation` & `max_review_cycles` (`409`), aligned canonical 16 SSE event types + `resync_required`, designated Python `sentinel_ai.investigation_events` as single event store, specified `X-Internal-Token` & concrete limits (`1 MiB`, `30s`, `15s`/`30m`), and added provider/model config, eval, audit, and Markdown export endpoints |

---

**End of SPEC-008**