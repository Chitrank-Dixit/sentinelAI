# SPEC-005: System Architecture and Service Boundaries

| Metadata | Value |
|---|---|
| Document ID | SPEC-005 |
| Title | System Architecture and Service Boundaries |
| Version | 1.1 |
| Status | Initial Specification |
| Parent Documents | SPEC-001, SPEC-002, SPEC-003, SPEC-004 |
| Last Updated | 2026-12-07 |
| Target Path | `docs/01-architecture/system-architecture.md` |

---

## 1. Purpose

This document defines the overall technical architecture of SentinelAI.

It establishes:

- System boundaries.
- Application components.
- Service responsibilities.
- Communication patterns.
- Integration boundaries.
- Investigation execution architecture.
- Data access boundaries.
- Failure handling.
- Deployment topology.
- Security boundaries.
- Scalability principles.

This specification translates the product requirements, use cases, and domain model into an implementable system architecture.

It does not define every API payload, database migration, LangGraph node, or frontend screen. Those are responsibilities of subsequent specifications.

## 2. Architecture Goals

The architecture must satisfy the following goals:

1. Provide a self-hosted AI investigation platform.
2. Integrate with existing observability systems rather than replacing them.
3. Separate application management from AI investigation execution.
4. Support local and remote AI model providers.
5. Support concurrent telemetry retrieval with bounded resource consumption.
6. Preserve durable investigation state.
7. Support partial provider failures.
8. Enable recovery after process or container restarts.
9. Maintain evidence provenance and traceability.
10. Allow future observability integrations without rewriting the investigation engine.
11. Support lightweight local deployment through Podman Compose.
12. Keep the MVP understandable and maintainable without premature distributed-system complexity.

## 3. Architecture Principles

### 3.1 Separation of responsibilities

Each application component must have a clearly defined responsibility.

Go owns application and integration operations.

Python owns AI investigation orchestration.

Next.js owns presentation and user interaction.

### 3.2 Explicit service boundaries

A service must not directly modify another service's authoritative data.

Cross-service operations must use documented APIs or messaging contracts.

### 3.3 Model independence

The AI Engine must communicate with models through an abstraction layer.

Business logic must not depend on one model provider's proprietary API.

### 3.4 Observability independence

The investigation workflow must consume normalized evidence rather than depend directly on a specific observability vendor.

### 3.5 Durable execution

Investigation requests, execution state, checkpoints, and results must be persisted appropriately.

### 3.6 Controlled concurrency

Concurrent retrieval and model operations must use explicit limits, timeouts, cancellation, and error handling.

### 3.7 Read-only production access

MVP integrations with production observability systems must be read-only.

The architecture must not expose arbitrary production command execution or automatic remediation.

### 3.8 Modular monolith first

The initial deployment consists of a small number of independently runnable application services.

Do not introduce additional microservices merely to create organizational separation.

## 4. System Context

SentinelAI operates between engineers, observability systems, and AI model providers.

### 4.1 Primary actors

- Engineer.
- Administrator.

### 4.2 External systems

- Grafana.
- Loki.
- Prometheus.
- Tempo.
- OpenTelemetry Collector.
- Ollama.
- LM Studio.
- Future compatible AI providers.
- Synthetic demo platform.

### 4.3 System context diagram

```mermaid
flowchart TB
    ENGINEER[Engineer]
    ADMIN[Administrator]

    SENTINEL[SentinelAI]

    OBS[Grafana LGTM]
    OTEL[OpenTelemetry Collector]
    MODEL[AI Model Provider]
    DEMO[Synthetic Demo Platform]

    ENGINEER --> SENTINEL
    ADMIN --> SENTINEL

    SENTINEL --> OBS
    OTEL --> OBS

    SENTINEL --> MODEL
    DEMO --> OBS
    DEMO --> SENTINEL
```

SentinelAI consumes operational evidence and produces investigation results. It does not replace the underlying telemetry collection or storage infrastructure.

## 5. Technology Architecture

The initial technology baseline is:

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | Next.js, React, TypeScript | User interface |
| Core backend | Go | Domain APIs and integration gateway |
| AI engine | Python, FastAPI | AI investigation execution |
| Workflow orchestration | LangGraph | Stateful investigation workflows |
| AI framework | LangChain where useful | Model and tool integrations |
| Database | PostgreSQL | Application and AI domain persistence |
| Observability | Grafana LGTM | External telemetry platform |
| Telemetry collection | OpenTelemetry Collector | Telemetry collection and forwarding |
| Container runtime | Podman | Local deployment |
| Container orchestration | Podman Compose | Multi-container local environment |
| Model inference | Ollama or LM Studio | Initial local model inference |

Technology versions must be pinned or documented in implementation configuration.

Alternative technologies require an ADR when they materially change architecture boundaries.

## 6. Container Architecture

SentinelAI MVP consists of three primary application services and supporting infrastructure.

```mermaid
flowchart LR
    Browser["Browser / Engineer"] -->|"HTTPS / REST & SSE"| Web["sentinel-web (Next.js)"]
    Web -->|"HTTP/JSON & SSE"| Go["sentinel-api (Go)"]
    Go -->|"HTTP/JSON (X-Internal-Token)"| Py["sentinel-ai (Python FastAPI + LangGraph)"]
    Go -->|"SQL (sentinel_app)"| PG[("sentinel-postgres")]
    Py -->|"SQL (sentinel_ai, sentinel_checkpoints)"| PG
    Py -->|"HTTP Read-Only"| LGTM["Grafana LGTM (Loki, Prometheus, Tempo)"]
    Py -->|"HTTP (host.containers.internal)"| LLM["Local/Remote LLM (Ollama / LM Studio)"]
```

### 6.1 Web Application

**Technology:** Next.js and TypeScript.

Responsibilities:

- Dashboard.
- Incident management interface.
- Service registry interface.
- Investigation monitoring.
- Evidence explorer.
- Hypothesis review.
- RCA report display.
- Human review actions.
- Provider configuration interface.

Constraints:

- Must not directly connect to PostgreSQL.
- Must not directly connect to observability providers.
- Must not invoke LangGraph directly.
- Must use Go public APIs.
- Must treat backend responses as authoritative.
- Must support reconnecting to investigation event streams.

### 6.2 Go Application Backend

**Technology:** Go.

Responsibilities:

- Public REST API.
- Application-level validation.
- Incident management.
- Service management.
- Deployment metadata management.
- Provider configuration management.
- Investigation request management.
- Durable investigation dispatch.
- Investigation progress event delivery.
- SSE connections to the frontend.
- Application-level authentication and authorization boundaries.
- Health and readiness endpoints.
- Application logging and metrics.

The Go backend is the primary application entry point.

#### Suggested internal structure

```text
backend/
├── cmd/
│   └── sentinel-api/
│       └── main.go
├── internal/
│   ├── api/
│   ├── incident/
│   ├── service/
│   ├── deployment/
│   ├── investigation/
│   ├── dispatch/
│   ├── ai/
│   ├── events/
│   ├── auth/
│   ├── repository/
│   └── config/
├── migrations/
├── tests/
├── go.mod
└── Containerfile
```

This structure is a recommended starting organization, not a requirement to create a separate package for every conceptual noun.

### 6.3 Python AI Engine

**Technology:** Python and FastAPI.

Responsibilities:

- Internal AI execution API.
- Investigation orchestration.
- LangGraph state management.
- Investigation planning.
- Specialized investigation responsibilities.
- Observability provider adapters (Loki, Prometheus, Tempo) and evidence normalization.
- Evidence analysis.
- Hypothesis generation.
- Hypothesis evaluation.
- RCA report generation.
- Model provider abstraction.
- Checkpoint persistence.
- AI evaluation and diagnostics.
- Investigation progress event production.

Constraints:

- Must not own public frontend APIs.
- Must not directly modify Go-owned database tables.
- Must enforce read-only, bounded queries against Grafana LGTM providers.
- Must validate all external and model-generated structured data.
- Must not execute arbitrary shell commands or SQL.
- Must not perform automatic production remediation.

#### Suggested internal structure (aligned with `src/`)

```text
src/
├── main.py
├── config.py
├── logging_config.py
├── api/
│   └── routes.py
├── engine/
│   ├── graph.py
│   ├── guardrails.py
│   ├── investigators.py
│   ├── runner.py
│   └── state_store.py
├── providers/
│   ├── base.py
│   ├── loki.py
│   ├── prometheus.py
│   ├── tempo.py
│   ├── redaction.py
│   └── registry.py
├── llm/
│   └── client.py
├── schemas/
├── eval/
└── persistence/
```

The internal structure may evolve as the implementation develops, provided service ownership remains unchanged.

## 7. Service Boundaries and Ownership

### 7.1 Go ownership

Go is the authoritative owner of:

- Public API.
- Incident and service domain operations.
- Deployment metadata.
- Provider configuration.
- Investigation dispatch.
- Frontend-facing progress streaming.

### 7.2 Python ownership

Python is the authoritative owner of:

- AI investigation execution.
- Investigation workflow state.
- Observability provider communication and evidence normalization (per ADR-001).
- Evidence records.
- Hypotheses.
- RCA reports.
- Human review records.
- AI tool execution metadata.
- Investigation events and AI audit records.
- Synthetic evaluation execution and results.
- LangGraph checkpoints.

### 7.3 Frontend ownership

Next.js owns:

- UI components.
- User interaction state.
- Client-side navigation.
- Display and filtering of API data.
- Event stream presentation.

The frontend must not implement authoritative business lifecycle transitions independently.

### 7.4 Prohibited dependencies

The following are prohibited:

1. Frontend direct database access.
2. Python direct writes to Go-owned schema.
3. Go direct writes to Python-owned schema.
4. Go implementation of LangGraph orchestration.
5. AI model calls from the frontend.
6. Arbitrary SQL or shell execution by agents.
7. Hidden cross-service dependencies through shared database tables.

## 8. Communication Architecture

### 8.1 Initial communication protocol

Use HTTP/JSON for application service communication.

gRPC is deferred unless a measurable performance or interoperability requirement justifies it.

### 8.2 Communication paths

| Source | Destination | Protocol | Purpose |
|---|---|---|---|
| Browser | Go backend | HTTP/REST | Public application API |
| Browser | Go backend | SSE | Investigation progress |
| Go backend | Python AI Engine | HTTP/JSON | Investigation dispatch, cancel, resume, and review submission |
| Go backend | Python AI Engine | HTTP/JSON | Read investigation state, evidence, reports, audit events, and SSE event replay |
| Go backend | Python AI Engine | HTTP/JSON | Observability/model connectivity tests and synthetic evaluation triggers |
| Python AI Engine | Go backend | HTTP/JSON | Progress event notifications |
| Go backend | PostgreSQL | PostgreSQL protocol | Application persistence (`sentinel_app`) |
| Python AI Engine | PostgreSQL | PostgreSQL protocol | AI domain persistence and checkpoints (`sentinel_ai`, `sentinel_checkpoints`) |
| Python AI Engine | Grafana/LGTM | HTTP APIs (Read-Only) | Telemetry retrieval and normalization |
| Python AI Engine | Model provider | Provider API | Model inference |

### 8.3 Internal API security

Internal APIs must not be exposed as public frontend endpoints.

Internal service communication must be restricted to trusted application components.

For MVP, Go ↔ Python internal HTTP endpoints must authenticate requests using a shared internal service token (e.g., `X-Internal-Token` header) over the private Compose network, with full mTLS/RBAC hardening deferred to `SPEC-016` (ADR-002).

Credentials must be supplied through secure configuration and never embedded in source code.

### 8.4 Request context propagation

Cross-service requests should propagate:

- Request ID.
- Correlation ID.
- Investigation ID where applicable.
- Timeout/deadline context.
- Trace context where available.

This enables end-to-end diagnostics across Go and Python.

## 9. Investigation Execution Architecture

### 9.1 Execution ownership

Go manages investigation initiation and application lifecycle.

Python executes the investigation.

### 9.2 Investigation initiation

The expected flow is:

1. Engineer requests an investigation through the frontend.
2. Go validates the request.
3. Go persists the relevant application state.
4. Go creates a durable dispatch/outbox record in the same transaction.
5. A dispatcher delivers the request to Python.
6. Python validates and accepts the request.
7. Python creates or retrieves the corresponding investigation execution state.
8. LangGraph begins execution.
9. Python publishes lifecycle and progress events to Go.
10. Go publishes those events to the frontend through SSE.

### 9.3 Durable dispatch

Dispatch must not rely on a fire-and-forget HTTP call.

The dispatcher must support:

- Retry.
- Idempotency.
- Duplicate delivery handling.
- Delivery status.
- Backoff.
- Failure diagnostics.
- Recovery after Go or Python restart.

A message may be delivered more than once. Logical investigation creation and execution must remain idempotent: duplicate dispatch for an already-existing `investigation_id` returns an idempotent acknowledgement or `409 Conflict` so the Go dispatcher can mark the outbox item acknowledged safely.

### 9.4 Investigation cancellation

1. Engineer submits cancellation through Go.
2. Go validates that the investigation is cancellable.
3. Go records the request.
4. Go forwards cancellation to Python.
5. Python propagates cancellation to active workflow operations.
6. Python persists the resulting execution state.
7. Go exposes the authoritative status to the frontend.

Cancellation must be cooperative and supported throughout the workflow.

### 9.5 Investigation resumption

1. Engineer requests resumption through Go.
2. Go validates the current lifecycle state.
3. Go forwards the resume request to Python.
4. Python loads the latest valid checkpoint.
5. Python validates recovery conditions.
6. LangGraph resumes eligible work.
7. Progress events are published.

### 9.6 Execution limits

The architecture must support configurable limits for:

- Maximum concurrent investigations.
- Maximum concurrent telemetry requests.
- Maximum investigation duration.
- Maximum workflow iterations.
- Maximum tool invocations.
- Maximum evidence volume.
- Maximum retry attempts.
- Model request timeouts.

Exact values are deployment configuration and will be defined in subsequent specifications.

## 10. Observability Integration Layer

### 10.1 Ownership

Per ADR-001, the **Python AI Engine** owns the external observability integration adapters (`src/providers/`) and evidence normalization, while Go owns persistent `Provider Configuration` metadata (`SPEC-004 §4.5`) and forwards connectivity-test requests to Python.

### 10.2 Supported MVP integrations

- Loki for log retrieval.
- Prometheus for metrics retrieval.
- Tempo for trace retrieval.
- Grafana for integration context where required.
- OpenTelemetry Collector for telemetry collection and forwarding.

### 10.3 Integration responsibilities

The gateway must:

- Validate retrieval requests.
- Resolve the configured provider.
- Apply query limits.
- Apply provider-specific authentication.
- Enforce timeouts.
- Handle provider failures.
- Normalize provider responses into canonical `EvidenceItem` records.
- Preserve provider provenance and apply secret/PII redaction.
- Return structured results and `ProviderError` records to the LangGraph workflow.
- Record operational metrics.

### 10.4 Adapter independence

Each provider adapter must implement a common internal integration contract.

The investigation workflow must not depend on Loki-specific or Prometheus-specific response structures.

Provider-specific implementation details must remain inside the adapter boundary.

### 10.5 Read-only access

MVP provider credentials must be configured with read-only permissions wherever supported.

The integration gateway must not expose arbitrary provider administration or data mutation operations.

## 11. AI Model Integration Architecture

### 11.1 Ownership

Python owns the model integration layer.

### 11.2 Provider abstraction

The AI Engine must provide a consistent internal model interface.

Initial provider support:

- Ollama.
- LM Studio.
- Compatible OpenAI-style endpoints where applicable.

Future providers may include hosted or self-hosted model services.

### 11.3 Provider configuration

Provider configuration should include:

- Provider type.
- Endpoint.
- Model identifier.
- Authentication reference (`secret_reference`, resolved at runtime from environment/secrets store per `SPEC-004 v1.1 §4.5`) where required.
- Inference parameters.
- Timeout configuration.
- Provider capability metadata.

### 11.4 Model independence

Investigation logic must not depend directly on one provider's proprietary request or response format.

Provider-specific conversion belongs inside the model adapter.

### 11.5 Model failure handling

The architecture must support:

- Connection failures.
- Inference timeouts.
- Rate limits.
- Invalid model responses.
- Structured output validation failures.
- Model context limitations.
- Provider unavailability.

Automatic provider fallback is not mandatory for MVP and must be explicitly configured if introduced.

## 12. Event and Progress Architecture

### 12.1 Event producer

Python produces investigation execution events.

Go produces application lifecycle events.

### 12.2 Event delivery

Python persists `InvestigationEvent` records with a monotonic `sequence_id` per investigation (`SPEC-004 v1.1 §4.14`) before pushing notifications to Go.

Go publishes frontend-facing SSE events. If Go is unavailable when Python pushes an event, the persisted event log remains authoritative.

### 12.3 Event characteristics

Events must contain, where applicable:

- Event ID.
- Event type.
- Investigation ID.
- Timestamp.
- Correlation ID.
- Stage or activity.
- Safe summary.
- Relevant status information.

### 12.4 Event reliability

SSE is a delivery mechanism, not the authoritative persistence layer.

The system must support:

- Reconnection with `Last-Event-ID`: Go queries Python's internal event replay endpoint (`sequence_id > Last-Event-ID`) before resuming live SSE streaming (ADR-003).
- State refresh through REST.
- Duplicate event tolerance.
- Event ordering where required.
- Detection of missing or stale progress information.

The detailed event schema is defined in SPEC-008.

## 13. Persistence Architecture

Follow SPEC-004.

Initial PostgreSQL organization:

- `sentinel_app`: Go-owned application schema.
- `sentinel_ai`: Python-owned AI domain schema.
- `sentinel_checkpoints`: Python-owned checkpoint persistence, subject to the selected LangGraph integration.

Requirements:

1. Separate database ownership.
2. Separate runtime roles.
3. No unrestricted cross-service writes.
4. Durable dispatch.
5. Stable cross-service identifiers.
6. Explicit transaction boundaries.
7. Checkpoint persistence.
8. Backup and recovery procedures.

Neither Go nor Python should maintain an independent authoritative copy of the other service's records.

## 14. Failure Management Architecture

### 14.1 General principles

Every service boundary must define:

- Timeout behavior.
- Retry eligibility.
- Maximum retry count.
- Error classification.
- Cancellation behavior.
- Partial-result behavior.
- Logging and diagnostics.

### 14.2 Go backend failure

If Go restarts:

- Persisted application state must remain available.
- Dispatch records must be recoverable.
- SSE connections may reconnect.
- In-progress requests must not be assumed successful merely because they were submitted.

### 14.3 Python AI Engine failure

If Python restarts:

- Durable dispatch must remain recoverable.
- Checkpoints must be available.
- Duplicate dispatch must be handled safely.
- Investigation state must be reconciled before resuming (transitioning orphaned `Running`/`Queued` investigations without valid checkpoints to `Failed` or `Paused` per `SPEC-004 v1.1 §15`).

### 14.4 PostgreSQL failure

If PostgreSQL is unavailable:

- New persistence-dependent operations must fail safely.
- The system must not report uncommitted results as durable.
- Recovery must not create duplicate logical records.
- Service readiness must accurately report database availability.

### 14.5 Observability provider failure

If an external provider fails:

- Other independent provider retrievals may continue.
- Failed retrievals must be recorded.
- Partial results must be retained.
- Provider unavailability must not be interpreted as absence of an event.

### 14.6 Model provider failure

If a model provider fails:

- Apply bounded retries where appropriate.
- Preserve existing checkpoints.
- Reject invalid model output.
- Pause or fail safely if execution cannot continue.

## 15. Security Architecture Boundaries

The architecture must define distinct trust zones:

1. Browser and user interface.
2. Public Go API.
3. Internal Go/Python communication.
4. Database services.
5. External observability providers.
6. AI model providers.

Security requirements:

- Public API input validation.
- Internal API authentication.
- Secure provider credentials.
- TLS configuration where applicable.
- Secret redaction.
- Restricted database roles.
- Read-only observability credentials.
- No arbitrary shell or SQL execution.
- No production mutation by investigation agents.
- Untrusted telemetry and model output validation.

Detailed security controls and threat modelling are defined in SPEC-016.

## 16. Deployment Architecture

### 16.1 Runtime

Use Podman and Podman Compose for local development and initial self-hosted deployment.

### 16.2 Application containers

- `sentinel-web`
- `sentinel-api`
- `sentinel-ai`

### 16.3 Infrastructure containers

- `sentinel-postgres`
- `sentinel-grafana`
- `sentinel-prometheus`
- `sentinel-loki`
- `sentinel-tempo`
- `sentinel-otel-collector`

### 16.4 Compose profiles

#### Core profile

Includes:

- PostgreSQL.
- Go API.
- Python AI Engine.

The core profile must be usable without starting the complete observability stack.

#### Web profile

Includes:

- Core.
- Next.js frontend.

#### Observability profile

Includes:

- Grafana.
- Prometheus.
- Loki.
- Tempo.
- OpenTelemetry Collector.

#### Full profile

Includes all SentinelAI application and local observability components.

#### Demo / Evaluation profile (Optional)

Includes the `Core` profile plus synthetic scenario runner / demo workload generator for `UC-017` evaluation.

### 16.5 Local model connectivity

Ollama and LM Studio initially run outside the Compose stack.

The AI Engine must use configurable model endpoints.

The architecture must not assume that `localhost` inside a container refers to the Windows host. Use `host.containers.internal` (or explicit `extra_hosts` mapping) for Podman container-to-host connectivity (ADR-005).

Host connectivity must be documented and configurable for the supported Podman environment.

### 16.6 Resource awareness

The default local deployment must avoid unnecessarily starting all optional services.

Illustrative baseline resource budgets per Compose profile:

| Profile | Target CPU | Target RAM | Storage |
|---|---|---|---|
| `Core` (`postgres`, `sentinel-api`, `sentinel-ai`) | 2 vCPU | 1.5–2 GB | 2 GB named volumes |
| `Web` (`Core` + `sentinel-web`) | 2–4 vCPU | 2–3 GB | 2 GB named volumes |
| `Observability` (`LGTM` + `OTel`) | 2–4 vCPU | 3–4 GB | 10 GB named volumes |
| `Full` (All services) | 4+ vCPU | 6+ GB | 12+ GB named volumes |

Containers must have sensible resource limits where appropriate.

Named volumes must be used for persistent data.

Destructive volume reset must require explicit operator action.

## 17. Scalability Strategy

The MVP must remain simple while preserving clear future expansion points.

### 17.1 Initial scaling

- Concurrent requests handled by Go.
- Bounded concurrent telemetry retrieval.
- Bounded investigation execution.
- Configurable worker limits.
- Database connection pool limits.
- Model inference concurrency limits.

### 17.2 Future expansion

Potential future capabilities:

- Multiple Python AI workers.
- Distributed investigation dispatch.
- Redis-backed coordination if justified.
- External queue integration if justified.
- Kubernetes deployment.
- Multi-user and multi-tenant support.
- Additional observability adapters.

These capabilities are not MVP requirements.

### 17.3 No premature distributed infrastructure

Do not introduce Kafka, Redis, service mesh, Kubernetes, or additional mandatory databases without a measurable requirement and approved ADR.

## 18. Architecture Decision Records

Material architecture changes must be documented through ADRs.

An ADR should include:

- Decision identifier.
- Context.
- Problem.
- Considered alternatives.
- Decision.
- Consequences.
- Status.
- Related specifications.

Decisions recorded or requiring explicit ADR documentation include:

- **ADR-001 (Adopted):** Python AI Engine owns observability adapters (`src/providers/`) and evidence normalization (`SPEC-005 v1.1 §10`).
- **ADR-002 (Adopted):** MVP internal `Go ↔ Python` authentication uses a shared `X-Internal-Token` secret over the private Compose network (`§8.3`).
- **ADR-003 (Adopted):** Python persists `InvestigationEvent` (`sequence_id`) and exposes replay for Go SSE `Last-Event-ID` reconnection (`§12.2`, `§12.4`).
- **ADR-004 (Adopted):** Go proxies Python internal REST APIs for reading `Evidence`, `RCA Reports`, `Reviews`, and `Audit` records (`§8.2`).
- **ADR-005 (Adopted):** Podman containers reach host-local Ollama/LM Studio via `host.containers.internal` (`§16.5`).
- Future ADRs required for: introducing a new service, gRPC, Redis/Kafka, changing database topology, or Kubernetes deployment.

## 19. Architecture Acceptance Criteria

| ID | Acceptance Criterion |
|---|---|
| ARCH-AC-001 | The system has documented context and container architecture diagrams. |
| ARCH-AC-002 | Go, Python, and Next.js responsibilities are explicitly separated. |
| ARCH-AC-003 | Go owns public APIs and application domain operations. |
| ARCH-AC-004 | Python owns LangGraph execution and AI investigation operations. |
| ARCH-AC-005 | Frontend communicates through the Go public API. |
| ARCH-AC-006 | Python retrieves and normalizes telemetry via provider-independent adapters (verified by mocked LGTM + `ProviderRegistry` tests). |
| ARCH-AC-007 | The initial internal service protocol is HTTP/JSON. |
| ARCH-AC-008 | Investigation dispatch is durable and idempotent. |
| ARCH-AC-009 | Investigation progress reaches the frontend through Go SSE. |
| ARCH-AC-010 | REST endpoints remain authoritative for investigation state. |
| ARCH-AC-011 | Model integration is provider-independent. |
| ARCH-AC-012 | PostgreSQL ownership follows SPEC-004. |
| ARCH-AC-013 | Failure and recovery boundaries are defined for each major service. |
| ARCH-AC-014 | The architecture supports partial observability provider failure. |
| ARCH-AC-015 | Production integrations remain read-only for MVP. |
| ARCH-AC-016 | Core, Web, Observability, and Full deployment profiles are defined. |
| ARCH-AC-017 | Local model connectivity is configurable without requiring a model container. |
| ARCH-AC-018 | No unnecessary distributed infrastructure is required for MVP. |

## 20. Traceability

This specification derives from:

- SPEC-001: Product Vision and Scope.
- SPEC-002: Software Requirements Specification.
- SPEC-003: Use Cases and User Journeys.
- SPEC-004: Domain Model and Data Architecture.

Every major architectural component must map to:

- Its responsibility.
- Its owning service.
- Its communication interfaces.
- Its persistence ownership.
- Its failure boundaries.
- Its acceptance criteria.

## 21. Dependencies on Subsequent Specifications

| Specification | Responsibility |
|---|---|
| SPEC-006 | Service Boundaries |
| SPEC-007 | Data Architecture and ERD |
| SPEC-008 | Public API and Internal API Contracts |
| SPEC-009 | Go Backend Engineering Design |
| SPEC-010 | Python AI Engine Design |
| SPEC-011 | LangGraph Investigation Workflow |
| SPEC-012 | Evidence and Hypothesis Models |
| SPEC-013 | Observability Integration Design |
| SPEC-014 | Frontend UX and Design Specification |
| SPEC-015 | Infrastructure and Podman Specification |
| SPEC-016 | Security and Threat Model |
| SPEC-017 | Testing and AI Evaluation |
| SPEC-018 | Reliability and Performance |
| SPEC-019 | Operations and Installation |
| SPEC-020 | Implementation Roadmap |

## 22. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-07 | Initial system architecture and service boundaries. |
| 1.1 | 2026-12-07 | Applied SPEC-005 review fixes (C-01, H-01–H-04, M-01–M-05, L-01): adopted ADR-001–ADR-005 (Python-owned LGTM adapters, X-Internal-Token, SSE replay, Go->Python read proxy, host.containers.internal), added container diagram, resource budgets, and aligned SPEC-006–SPEC-020 index. |