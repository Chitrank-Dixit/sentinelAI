# SPEC-004: Domain Model and Data Architecture

| Metadata | Value |
|---|---|
| Document ID | SPEC-004 |
| Title | Domain Model and Data Architecture |
| Version | 1.1 |
| Status | Initial Specification |
| Parent Documents | SPEC-001, SPEC-002, SPEC-003 |
| Last Updated | 2026-12-07 |
| Target Path | `docs/01-architecture/domain-model.md` |

---

## 1. Purpose

This document defines the logical domain model, data ownership boundaries, persistence architecture, and data integrity requirements for SentinelAI.

It establishes a shared understanding of the information managed by the Go application backend and Python AI Engine.

The specification covers:

- Core domain entities and their responsibilities.
- Entity relationships and cardinality.
- Entity lifecycle and state ownership.
- PostgreSQL schema organization.
- Service-level data ownership.
- Persistence and transaction boundaries.
- Evidence and telemetry data storage.
- LangGraph checkpoint persistence.
- Report versioning and human review.
- Data integrity and idempotency.
- Retention, security, and indexing principles.

This document defines the logical data architecture. Exact SQL migrations, ORM mappings, column-level implementation details, and API serialization contracts will be defined during implementation and subsequent specifications.

## 2. Architectural Principles

### 2.1 Single ownership

Every persistent domain entity must have one authoritative owning service.

Other services may read its data through explicitly defined contracts, but must not independently modify its records.

### 2.2 Separation of domain data and execution state

Business records and AI workflow execution state are different categories of information.

- Domain data represents the operational and investigative information managed by SentinelAI.
- Execution state represents the internal progress and recoverability of AI workflows.

These must not be conflated.

### 2.3 Evidence and conclusions are separate

Collected telemetry, evidence, AI-generated hypotheses, and final RCA reports must remain distinct data concepts.

A conclusion must be traceable to the evidence that supports or contradicts it.

### 2.4 Durable state

Investigation state must survive application restarts and recoverable failures.

In-memory execution state alone is insufficient.

### 2.5 Provider independence

Domain records must not depend on one observability vendor's proprietary data model.

Provider-specific information must be retained as source metadata where required, while normalized evidence follows SentinelAI's common domain model.

### 2.6 Bounded data

Large raw telemetry payloads must not be copied indiscriminately into application tables, AI workflow state, or LangGraph checkpoints.

Storage must be bounded and source references preserved.

### 2.7 Evolution without premature complexity

The MVP should use PostgreSQL without introducing Kafka, Neo4j, a vector database, or a separate distributed storage system.

Future expansion must remain possible without requiring those components initially.

## 3. Data Ownership Architecture

### 3.1 Go-owned application domain

The Go backend is the authoritative owner of the following data:

| Entity | Responsibility |
|---|---|
| Service | Registered application services and telemetry mappings |
| Incident | Operational incident records and lifecycle |
| Deployment | Deployment events and release metadata |
| Provider Configuration | Observability and model provider configuration |
| Investigation Dispatch | Durable requests to execute investigations |
| Application Event | Application-level lifecycle events where required |
| Audit Event (App) | Immutable audit trail for Go-owned actions |

The Go backend owns all public APIs and application-level validation for these records.

### 3.2 Python-owned investigation domain

The Python AI Engine is the authoritative owner of:

| Entity | Responsibility |
|---|---|
| Investigation | AI investigation execution metadata |
| Investigation Iteration | Per-iteration loop history and budget tracking |
| Evidence | Normalized collected evidence and provenance |
| Hypothesis | Candidate root causes and evaluation state |
| Hypothesis Evidence | Relationship between hypotheses and evidence |
| RCA Report | Versioned investigation conclusions |
| Review | Human review records and feedback |
| Tool Execution | AI tool execution metadata |
| Model Usage | LLM token and latency usage telemetry |
| Investigation Event | Canonical investigation progress events for SSE and replay |
| Audit Event (AI) | Immutable audit trail for AI/review/cancellation actions |
| Evaluation Scenario & Result | Synthetic evaluation definitions and scored outcomes |

The AI Engine is responsible for persistence and lifecycle management of these entities.

### 3.3 LangGraph execution persistence

LangGraph checkpoint state belongs to the Python AI Engine.

It is used to recover workflow execution, including:

- Current workflow state.
- Completed nodes.
- Pending nodes.
- Execution metadata.
- Checkpoint identifiers.
- Resume information.

Checkpoint storage must not be treated as the canonical source of application domain records.

### 3.4 Database ownership

Initial PostgreSQL topology:

- `sentinel_app`: Go-owned schema.
- `sentinel_ai`: Python-owned schema.
- A separate LangGraph checkpoint schema or the checkpoint integration's documented table layout, owned by Python.

Each service must use a database role with permissions limited to its own schema and explicitly granted access.

Cross-schema writes are prohibited except through an explicitly approved migration or administrative process.

Cross-service references must use stable identifiers and service contracts.

## 4. Domain Entity Definitions

### 4.1 Service

**Owner:** Go backend.

Represents an application or logical service that SentinelAI can investigate.

Responsibilities:

- Identify the application service.
- Associate incidents with affected services.
- Map telemetry identifiers to provider resources.
- Store environment and descriptive metadata.
- Optionally describe service dependencies.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable service identifier |
| name | Human-readable service name |
| description | Optional description |
| environment | Environment such as development, staging, or production |
| service_type | Service classification (api, worker, database, cache, gateway, other) |
| active | Whether the service is active for new incident associations |
| telemetry_mapping | Provider-independent mapping to telemetry identifiers |
| dependency_metadata | Optional dependency information |
| created_at | Creation timestamp |
| updated_at | Last update timestamp |

Rules:

- Service identifiers must be unique within the applicable MVP scope.
- Telemetry mappings must be validated.
- Service registration must not require existing telemetry.
- Missing telemetry must be represented explicitly during investigation.

### 4.2 Incident

**Owner:** Go backend.

Represents an operational problem requiring investigation.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable incident identifier |
| title | Incident title |
| description | Incident description |
| severity | Incident severity |
| status | Incident lifecycle status |
| started_at | Observed incident start time |
| ended_at | Optional incident end time |
| created_at | Record creation timestamp |
| updated_at | Last update timestamp |
| tags | Optional incident classification tags |
| context | Structured additional context |

Relationships:

- An incident may affect one or more services.
- An incident may have multiple investigations.
- An incident may be associated with deployment events.

Rules:

- Incident creation does not automatically initiate investigation in the MVP.
- Incident lifecycle is independent of investigation lifecycle.
- Multiple investigations may exist for one incident.
- Incident updates must preserve audit-relevant history where applicable.

### 4.3 Incident-Service Association

**Owner:** Go backend.

Represents the relationship between an incident and affected services.

The relationship should support zero, one, or multiple services per incident (unassociated incidents have zero association rows).

Conceptual attributes:

- incident_id
- service_id
- association_type, where required
- created_at

A many-to-many relationship is preferred over embedding a single service identifier directly into the Incident model.

### 4.4 Deployment

**Owner:** Go backend.

Represents a deployment or release event associated with an application service.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable deployment identifier |
| service_id | Associated service |
| version | Release or deployment version |
| environment | Target environment |
| deployed_at | Deployment timestamp |
| source | Originating deployment system |
| metadata | Additional deployment information |

Deployment information may be manually supplied or integrated from external systems in future milestones.

MVP must support storing deployment context when available, but does not require a complete CI/CD integration.

### 4.5 Provider Configuration

**Owner:** Go backend.

Represents connection configuration for external systems.

Provider categories include:

- Observability providers.
- AI model providers.

Conceptual attributes:

- id
- provider_type
- provider_name
- endpoint
- configuration
- secret_reference
- enabled
- created_at
- updated_at

Rules:

- Credentials must never be stored as plaintext in ordinary application records.
- Secrets must be redacted from logs and API responses.
- Provider-specific configuration must not leak into unrelated domain entities.
- Provider health is runtime information and should not be confused with configuration validity.
- **Cross-service secret resolution:** When dispatching an investigation to the Python AI Engine, Go passes non-secret provider metadata and `secret_reference` handles rather than plaintext credentials; Python resolves `secret_reference` at runtime from the configured environment/secrets provider and never persists credentials in `Investigation`, `Tool Execution`, or `sentinel_checkpoints`.

### 4.5a Investigation Dispatch

**Owner:** Go backend.

Represents a durable, idempotent request to start an investigation in the Python AI Engine (transactional outbox).

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable dispatch identifier |
| incident_id | Associated incident identifier |
| investigation_id | Target investigation identifier |
| idempotency_key | Deterministic deduplication key |
| status | Dispatch state (`pending`, `dispatched`, `acknowledged`, `failed`) |
| attempt_count | Number of delivery attempts |
| next_retry_at | Scheduled time for next retry |
| last_error | Safe summary of last delivery error |
| created_at | Creation timestamp |
| updated_at | Last update timestamp |

### 4.6 Investigation

**Owner:** Python AI Engine.

Represents one execution of an AI investigation against an incident.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable investigation identifier |
| incident_id | Associated Go-owned incident identifier |
| status | Investigation lifecycle state |
| current_step | Last completed workflow step |
| iteration | Current investigation loop iteration count |
| checkpoint_thread_id | Stable LangGraph thread identifier |
| trigger_type | Manual or future automated trigger |
| scope | Investigation time range and service scope |
| execution_config | Relevant workflow configuration |
| started_at | Execution start timestamp |
| completed_at | Execution completion timestamp |
| created_at | Record creation timestamp |
| updated_at | Last update timestamp |
| failure_reason | Safe failure summary where applicable |

Rules:

- Investigation must reference a valid incident identifier.
- Investigation must have an independent lifecycle.
- Multiple investigations may reference one incident.
- An investigation must have a stable identifier suitable for LangGraph thread/checkpoint association.
- Investigation status must not be inferred solely from the existence of a checkpoint.
- Investigation transitions must be validated by the owning service.

### 4.7 Evidence

**Owner:** Python AI Engine.

Represents a normalized observation collected during an investigation.

Evidence types include:

- Log evidence.
- Metric evidence.
- Trace evidence.
- Deployment evidence.
- Service health evidence.
- Investigation observation.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable evidence identifier |
| investigation_id | Owning investigation |
| evidence_type | Normalized evidence category |
| source_provider | Provider that supplied the evidence |
| source_reference | Original provider resource or query reference |
| service_id | Associated service identifier |
| observed_at | Time represented by the evidence (nullable) |
| timestamp_available | Explicit boolean indicating whether observation time is available |
| content_origin | Distinguishes raw observation, normalized snapshot, or AI observation |
| collected_at | Time SentinelAI collected it |
| summary | Human-readable evidence summary |
| payload_reference | Optional reference to stored payload |
| payload_snapshot | Optional bounded normalized snapshot |
| provenance | Source and retrieval metadata |
| limitations | Truncation, missing fields, or retrieval limitations |

Rules:

- Evidence must preserve provenance.
- Evidence must distinguish observation time from collection time.
- Evidence must identify whether content is a raw observation, a transformed representation, or an AI-generated summary.
- Large raw telemetry payloads must not be stored in LangGraph state.
- Evidence snapshots must have configured size limits.
- Provider query references must be retained where practical.
- Missing or unavailable sources must be recorded separately from successfully retrieved empty results.

### 4.8 Hypothesis

**Owner:** Python AI Engine.

Represents a candidate explanation for an incident.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable hypothesis identifier |
| investigation_id | Associated investigation |
| description | Candidate root cause |
| reasoning_summary | Concise explanation |
| status | Candidate evaluation state |
| confidence_label | Qualitative uncertainty representation |
| evaluation_summary | Evaluation result |
| created_at | Creation timestamp |
| updated_at | Last update timestamp |

Rules:

- Hypotheses must be associated with an investigation.
- A hypothesis must not be presented as an established fact solely because a model generated it.
- Supporting and contradicting evidence must be represented explicitly.
- Qualitative confidence must not be represented as a calibrated probability without evaluation demonstrating calibration.
- Hypotheses may be superseded by later investigation results without deleting historical records.

### 4.9 Hypothesis Evidence

**Owner:** Python AI Engine.

Represents the relationship between a hypothesis and a piece of evidence.

Conceptual attributes:

- id
- hypothesis_id
- evidence_id
- relationship_type
- explanation

Supported relationship types:

- Supporting.
- Contradicting.
- Contextual.

Rules:

- The same evidence may relate to multiple hypotheses.
- A hypothesis may reference multiple evidence records.
- Relationship explanations must not change the underlying evidence.
- Invalid evidence references must be rejected.

### 4.10 RCA Report

**Owner:** Python AI Engine.

Represents a structured, versioned investigation result.

Conceptual attributes:

| Attribute | Description |
|---|---|
| id | Stable report identifier |
| investigation_id | Associated investigation |
| version | Monotonically increasing version number |
| outcome | Supported root cause, multiple plausible causes, or inconclusive |
| executive_summary | Short incident summary |
| root_cause | Root cause description when supported |
| impact | Known or estimated impact |
| timeline | Relevant event timeline |
| contributing_factors | Supported contributing factors |
| alternative_hypotheses | Alternative candidate hypotheses evaluated |
| confidence_assessment | Qualitative confidence rationale |
| limitations | Investigation limitations and missing information |
| recommendations | Advisory recommendations |
| evidence_references | Referenced supporting evidence identifiers |
| contradicting_evidence_references | Referenced contradicting evidence identifiers |
| review_status | Current human review status (`pending_review`, `accepted`, `rejected`, `needs_more_investigation`) |
| created_at | Report creation timestamp |

Rules:

- Reports must be immutable after publication.
- Changes must produce a new report version.
- Every report must reference the investigation that produced it.
- A report must distinguish facts, hypotheses, inferences, and recommendations.
- An inconclusive report is a valid result.
- Recommendations do not authorize production changes.
- Report version numbers must be unique within an investigation.

### 4.11 Review

**Owner:** Python AI Engine.

Represents a human decision regarding a particular RCA report version.

Conceptual attributes:

- id
- investigation_id
- report_id
- report_version
- decision
- comments
- reviewer_reference
- created_at

Supported decisions:

- Accepted.
- Rejected.
- Additional Investigation Requested.

Rules:

- Every review must reference a specific report version.
- A review must not silently change an existing report.
- Multiple reviews may exist for one investigation.
- Review history must be retained.
- In MVP, reviewer identity may use a local administrative identity or an explicitly defined local reviewer reference. Full user and RBAC models are deferred.

### 4.12 Tool Execution

**Owner:** Python AI Engine.

Represents an invocation of an investigation tool.

Conceptual attributes:

- id
- investigation_id
- tool_name
- operation
- status
- started_at
- completed_at
- duration
- error_category
- input_summary
- output_summary
- retry_count

Rules:

- Sensitive credentials must not be stored in input or output summaries.
- Large tool outputs must not be duplicated unnecessarily.
- Tool execution must be bounded by configured timeout and execution budgets.
- Tool executions must be observable and attributable to an investigation.

### 4.13 Audit Event

**Owner:** Go backend (for `sentinel_app` actions) and Python AI Engine (for `sentinel_ai` actions).

Represents an immutable audit log entry for sensitive or lifecycle-changing actions (incident transitions, service activation/deactivation, integration updates, investigation cancellation, and human reviews).

Conceptual attributes: `id`, `action`, `actor`, `resource_type`, `resource_id`, `details`, `occurred_at`.

### 4.14 Investigation Event

**Owner:** Python AI Engine.

Represents a canonical investigation progress event (`SPEC-002 §11.2`) with a monotonic `sequence_id` per investigation to support live SSE streaming and `Last-Event-ID` replay (`ERR-014`).

Conceptual attributes: `id`, `investigation_id`, `sequence_id`, `event_type`, `status`, `step`, `message`, `metadata`, `timestamp`.

### 4.15 Investigation Iteration & Model Usage

**Owner:** Python AI Engine.

- **Investigation Iteration:** Records per-loop execution metrics (`iteration`, `started_at`, `completed_at`, `evidence_added`, `errors_recorded`, `hypotheses_generated`, `needs_more_evidence`) per `FR-112`.
- **Model Usage:** Records LLM token and latency telemetry (`provider`, `model_name`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency_ms`, `recorded_at`) per `FR-146` and `AIQ-010`.

### 4.16 Synthetic Evaluation Scenario & Result

**Owner:** Python AI Engine.

- **Evaluation Scenario:** Ground-truth synthetic incident definition (`scenario_id`, `name`, `incident_context`, `telemetry_items`, `expected_status`, `expected_evidence_ids`, `expected_root_cause_keywords`, `expect_inconclusive`).
- **Evaluation Result:** Scored outcome (`id`, `scenario_id`, `investigation_id`, `passed`, `evidence_recall`, `keyword_match_ratio`, `status_matched`, `inconclusive_matched`, `evaluated_at`) kept strictly separate from production RCA reports (`AIQ-008`, `AC-012`).

## 5. Entity Relationships

The logical relationship model includes:

1. Service to Incident: many-to-many through Incident-Service Association.
2. Service to Deployment: one-to-many.
3. Incident to Investigation: one-to-many.
4. Investigation to Evidence: one-to-many.
5. Investigation to Hypothesis: one-to-many.
6. Hypothesis to Evidence: many-to-many through Hypothesis Evidence.
7. Investigation to RCA Report: one-to-many.
8. RCA Report to Review: one-to-many.
9. Investigation to Tool Execution: one-to-many.
10. Incident to Investigation Dispatch: one-to-many.
11. Investigation to Investigation Event: one-to-many.
12. Investigation to Investigation Iteration: one-to-many.
13. Investigation to Model Usage: one-to-many.
14. Evaluation Scenario to Evaluation Result: one-to-many.

Cross-service relationships use stable identifiers. They do not require cross-schema foreign keys.

### 5.1 Logical ER diagram

> Note: `uuid`, `string`, `integer`, `timestamp`, and `jsonb` in the diagram below are illustrative PostgreSQL target types; exact physical DDL belongs to `SPEC-007` and migrations.

```mermaid
erDiagram
    SERVICE ||--o{ INCIDENT_SERVICE : associated_with
    INCIDENT ||--o{ INCIDENT_SERVICE : affects
    SERVICE ||--o{ DEPLOYMENT : receives

    INCIDENT ||--o{ INVESTIGATION : investigated_by

    INVESTIGATION ||--o{ EVIDENCE : collects
    INVESTIGATION ||--o{ HYPOTHESIS : generates
    INVESTIGATION ||--o{ RCA_REPORT : produces
    INVESTIGATION ||--o{ TOOL_EXECUTION : executes

    HYPOTHESIS ||--o{ HYPOTHESIS_EVIDENCE : references
    EVIDENCE ||--o{ HYPOTHESIS_EVIDENCE : linked_to

    RCA_REPORT ||--o{ REVIEW : reviewed_by

    SERVICE {
        uuid id PK
        string name
        string environment
        string service_type
        boolean active
        jsonb telemetry_mapping
    }

    INCIDENT {
        uuid id PK
        string title
        string severity
        string status
        timestamp started_at
        timestamp ended_at
    }

    INCIDENT_SERVICE {
        uuid incident_id FK
        uuid service_id FK
        string association_type
        timestamp created_at
    }

    DEPLOYMENT {
        uuid id PK
        uuid service_id
        string version
        timestamp deployed_at
    }

    INVESTIGATION {
        uuid id PK
        uuid incident_id
        string status
        string trigger_type
        timestamp started_at
        timestamp completed_at
    }

    EVIDENCE {
        uuid id PK
        uuid investigation_id FK
        uuid service_id
        string evidence_type
        string source_provider
        timestamp observed_at
        boolean timestamp_available
        timestamp collected_at
    }

    HYPOTHESIS {
        uuid id PK
        uuid investigation_id
        string description
        string status
    }

    HYPOTHESIS_EVIDENCE {
        uuid id PK
        uuid hypothesis_id
        uuid evidence_id
        string relationship_type
    }

    RCA_REPORT {
        uuid id PK
        uuid investigation_id
        integer version
        string outcome
    }

    REVIEW {
        uuid id PK
        uuid investigation_id FK
        uuid report_id FK
        integer report_version
        string decision
    }

    TOOL_EXECUTION {
        uuid id PK
        uuid investigation_id
        string tool_name
        string status
    }
```

## 6. Lifecycle and State Ownership

### 6.1 Incident lifecycle

**Owner:** Go backend.

The incident lifecycle follows SPEC-002:

- Open
- Investigating
- Resolved
- Closed

The incident lifecycle must remain independent of investigation execution state.

An incident may have multiple investigations without creating a new incident record.

### 6.2 Investigation lifecycle

**Owner:** Python AI Engine.

Supported states:

- Pending
- Queued
- Running
- Waiting for Review
- Paused
- Completed
- Inconclusive
- Failed
- Cancelled

The owning service must validate legal transitions.

An investigation can be resumed only when its state and checkpoint permit safe continuation.

### 6.3 Evidence lifecycle

Evidence should be append-oriented.

Once committed, evidence must not be silently overwritten.

If evidence needs correction or replacement, the system must retain sufficient history or explicitly record the correction.

### 6.4 Hypothesis lifecycle

A hypothesis may move through states representing:

- Candidate.
- Under Evaluation.
- Supported.
- Contradicted.
- Inconclusive.
- Superseded.

Exact transition rules will be specified in the investigation workflow specification.

### 6.5 RCA report lifecycle

Reports are immutable versions.

An investigation may produce version 1, version 2, and subsequent versions.

A new version must not overwrite the previous version.

### 6.6 Review lifecycle

Review decisions are append-only records.

A subsequent review creates a new record rather than modifying the historical decision.

## 7. PostgreSQL Architecture

### 7.1 Initial topology

Use one PostgreSQL instance with logical schema separation.

```text
PostgreSQL
│
├── sentinel_app
│   ├── services
│   ├── incidents
│   ├── incident_services
│   ├── deployments
│   ├── provider_configurations
│   ├── investigation_dispatch
│   ├── application_events
│   └── audit_events
│
├── sentinel_ai
│   ├── investigations
│   ├── investigation_iterations
│   ├── evidence
│   ├── hypotheses
│   ├── hypothesis_evidence
│   ├── rca_reports
│   ├── reviews
│   ├── tool_executions
│   ├── model_usage
│   ├── investigation_events
│   ├── audit_events
│   ├── evaluation_scenarios
│   └── evaluation_results
│
└── sentinel_checkpoints
    └── LangGraph persistence tables
```

The checkpoint schema is illustrative. The actual table organization must follow the selected LangGraph PostgreSQL checkpoint integration and its supported migrations.

### 7.2 Database roles

At minimum:

- `sentinel_app_owner`: owns Go application schema.
- `sentinel_app_runtime`: runtime access for Go.
- `sentinel_ai_owner`: owns Python AI schema (`sentinel_ai`) and `sentinel_checkpoints` schema.
- `sentinel_ai_runtime`: runtime access for Python (`sentinel_ai` and `sentinel_checkpoints`).
- A migration role or controlled migration process.

Runtime roles must not have unrestricted database ownership privileges.

The AI Engine must not have write access to `sentinel_app`.

The Go backend must not have write access to `sentinel_ai` or checkpoint tables.

### 7.3 Database access libraries

Initial implementation direction:

| Component | Preferred approach |
|---|---|
| Go | pgx with sqlc |
| Python | SQLAlchemy |
| Python migrations | Alembic |
| Database | PostgreSQL |
| Flexible structured metadata | JSONB |

These are architecture defaults. Any alternative must be justified through an Architecture Decision Record.

## 8. Persistence and Transaction Boundaries

### 8.1 Go application transactions

Go owns transactions for application records.

Examples:

- Creating an incident and its service associations.
- Updating incident lifecycle.
- Saving provider configuration.
- Creating an investigation dispatch record.

### 8.2 Python investigation transactions

Python owns transactions for AI investigation records.

Examples:

- Creating an investigation.
- Persisting evidence.
- Persisting hypotheses.
- Creating report versions.
- Recording review decisions.
- Persisting tool execution metadata.

### 8.3 Durable dispatch

Starting an investigation involves two independently owned services.

The system must prevent the following failure:

1. Go creates an investigation request.
2. The database transaction commits.
3. The AI Engine is never notified.
4. The investigation remains permanently queued without execution.

Use a transactional outbox or an equivalent durable dispatch mechanism.

The outbox record must be committed in the same Go database transaction as the relevant application state change.

A dispatcher delivers the request to the AI Engine.

Dispatch must be retryable and idempotent.

### 8.4 Cross-service consistency

The architecture uses explicit service communication and eventual consistency where appropriate.

It must not assume a distributed transaction across Go and Python.

Each service must expose authoritative state through its own API.

Cross-service commands initiated via the Go public API (`Cancel Investigation` and `Submit Review`) must be forwarded to the Python AI Engine over explicit internal contracts with idempotency keys so retries do not create duplicate reviews or inconsistent cancellation states.

## 9. Evidence Storage Strategy

### 9.1 Evidence representation

Evidence must contain enough normalized information to support investigation, explanation, and review.

Evidence should retain:

- Source provider.
- Original source reference.
- Service association.
- Observation timestamp.
- Collection timestamp.
- Normalized summary.
- Bounded structured snapshot where useful.
- Retrieval limitations.
- Provenance metadata.

### 9.2 Raw telemetry

Raw logs, metrics, and traces may be large or sensitive.

The MVP must not indiscriminately copy complete provider datasets into PostgreSQL.

Prefer:

1. Normalized evidence metadata.
2. Bounded evidence snapshots.
3. Source references for retrieving original telemetry.
4. Optional external payload storage if a later requirement justifies it.

### 9.3 Evidence immutability

Committed evidence should be immutable.

New retrievals should normally create new evidence records.

If duplicate evidence is detected, the system may deduplicate using a documented deterministic identity strategy, provided provenance and investigation boundaries are preserved.

### 9.4 Evidence and AI summaries

An AI-generated summary is not the original observation.

The data model must distinguish:

- Original provider observation.
- Normalized evidence.
- AI-generated summary or interpretation.

## 10. LangGraph Persistence

The Python AI Engine owns LangGraph checkpoint persistence.

### 10.1 Checkpoint requirements

Checkpoints must support:

- Investigation resumption.
- Process restart recovery.
- Workflow state inspection.
- Bounded state persistence.
- Execution correlation.
- Version-aware recovery where supported.

### 10.2 Checkpoint identity

The investigation identifier must be associated with the LangGraph thread or equivalent checkpoint identity.

A stable mapping must exist between:

- Investigation ID.
- LangGraph thread ID.
- Checkpoint ID.
- Workflow execution metadata.

### 10.3 Checkpoint contents

Checkpoint state should contain only the information needed to resume the workflow.

Avoid storing:

- Large raw log collections.
- Full trace payloads.
- Unbounded provider responses.
- Credentials.
- Unnecessary copies of domain records.

Store references to persisted evidence instead.

### 10.4 Checkpoint recovery

The AI Engine must validate persisted state before resuming.

A missing or corrupt checkpoint must not result in fabricated execution progress.

Recovery failures must be observable.

## 11. Data Integrity and Idempotency

The system must enforce:

1. Stable primary identifiers.
2. Referential integrity within each owning schema.
3. Valid lifecycle transitions.
4. Unique report version numbers per investigation.
5. Valid hypothesis-to-evidence relationships.
6. Valid review-to-report-version relationships.
7. Bounded JSONB metadata.
8. Valid timestamp ranges.
9. Idempotent investigation dispatch.
10. Safe retries of persistence operations.

### 11.1 Identifier strategy

Use UUID identifiers for primary domain entities.

Cross-service references must use the same identifier representation.

Identifiers must not depend on sequential business meaning.

### 11.2 Idempotency

Operations that may be retried must have explicit idempotency behavior.

Examples:

- Investigation dispatch.
- Investigation creation requests.
- Evidence ingestion where deterministic deduplication is appropriate.
- Review submission where duplicate submission must be prevented (enforced via idempotency key or unique `(report_id, report_version, reviewer_reference, decision)` semantics).
- Checkpoint recovery.

An idempotent operation must not create duplicate logical results.

## 12. Data Retention and Archival

MVP must define configurable retention policies for:

- Incidents.
- Investigations.
- Evidence.
- RCA report versions.
- Review history.
- Tool execution records.
- Model usage records.
- Investigation events.
- Audit events (retained for compliance/traceability).
- Evaluation scenarios and results.
- LangGraph checkpoints.
- Application events.

Initial principles:

1. Do not delete report versions required for auditability.
2. Preserve review history.
3. Retention of evidence must account for report references.
4. Checkpoints may have a shorter retention period than final reports, subject to recovery and audit requirements.
5. Retention must not silently remove records still needed by active investigations.
6. Destructive cleanup must be explicit and observable.
7. Backup and restore procedures must account for both application and AI schemas.

Exact retention durations remain an operational configuration decision and must be documented before production deployment.

## 13. Security and Privacy

Data architecture must enforce:

- No plaintext credentials in application domain records.
- No credentials in AI checkpoints.
- Secret redaction in logs and tool metadata.
- Explicit control of telemetry snapshots.
- Bounded storage of potentially sensitive log content.
- Secure provider configuration.
- Database role separation.
- No arbitrary SQL execution by the AI Engine.
- No arbitrary shell execution as part of investigation.
- Controlled access to evidence and RCA reports.

Telemetry must be treated as untrusted input.

Future multi-user support must introduce ownership and authorization rules without relying on implicit trust in frontend-supplied identifiers.

## 14. Indexing and Query Strategy

Indexes should support the actual application access patterns.

Expected query patterns include:

### Go application schema

- List incidents by status and severity.
- Find incidents by creation time and start time.
- Retrieve incidents affecting a service.
- Find deployments for a service within a time range.
- Retrieve pending investigation dispatch records.
- Identify stale or retryable dispatch operations.

### Python AI schema

- Retrieve investigations by incident.
- Retrieve investigations by status.
- List evidence by investigation and type.
- Query evidence by observation time.
- Retrieve hypotheses for an investigation.
- Retrieve evidence linked to a hypothesis.
- Retrieve report versions for an investigation.
- Retrieve reviews for a report.
- Find failed tool executions.

Indexes must be introduced based on query patterns and measured performance.

Do not add unnecessary indexes to every JSONB field.

## 15. Backup and Recovery

The database architecture must support:

- Consistent PostgreSQL backups.
- Restore of application and AI schemas.
- Checkpoint recovery.
- Validation of restored data.
- Documented backup and recovery procedures.

Because domain state and checkpoint state are separate concepts, recovery procedures must address possible inconsistencies between them.

The system must be able to identify investigations whose checkpoint or domain metadata is missing or inconsistent.

If an investigation is found in `Running` or `Queued` status after restore/restart without a valid corresponding checkpoint, it must transition to `Failed` (or `Paused` if retryable) with an observable diagnostic rather than hanging indefinitely.

## 16. Explicitly Deferred Data Architecture

The following are not required for MVP:

- Dedicated vector database.
- Neo4j or graph database.
- Kafka or distributed event streaming.
- Redis as a mandatory persistence dependency.
- Multi-tenant database isolation.
- Enterprise user and organization schemas.
- Data warehouse.
- Dedicated time-series database for SentinelAI domain data.
- Distributed transaction coordination.
- Automatic remediation history.

Future adoption requires a documented requirement and architecture decision.

## 17. Acceptance Criteria

| ID | Acceptance Criterion |
|---|---|
| DM-AC-001 | Every core domain entity has a documented purpose and ownership boundary. |
| DM-AC-002 | Entity relationships and cardinality are explicitly defined. |
| DM-AC-003 | Go and Python have separate authoritative data ownership. |
| DM-AC-004 | PostgreSQL schemas and runtime database permissions reflect service ownership (verified by confirming `sentinel_ai_runtime` receives permission denied on `sentinel_app` writes). |
| DM-AC-005 | Cross-service references use stable identifiers. |
| DM-AC-006 | Investigation dispatch is durable and retryable (verified under simulated post-commit notification failure). |
| DM-AC-007 | Evidence preserves source provenance and timestamps. |
| DM-AC-008 | Evidence storage is bounded and avoids indiscriminate raw telemetry duplication. |
| DM-AC-009 | Hypotheses can reference supporting and contradicting evidence. |
| DM-AC-010 | RCA report versions are immutable and uniquely identifiable. |
| DM-AC-011 | Reviews reference the exact report version reviewed. |
| DM-AC-012 | LangGraph checkpoints are persisted independently of domain records. |
| DM-AC-013 | Investigation recovery does not duplicate committed results. |
| DM-AC-014 | Retention and backup requirements account for both domain and checkpoint data. |
| DM-AC-015 | Sensitive data and credentials are excluded from checkpoints and ordinary logs. |
| DM-AC-016 | The MVP can operate using PostgreSQL without additional mandatory databases. |

## 18. Traceability

This specification derives from:

- SPEC-001: Product Vision and Scope.
- SPEC-002: Software Requirements Specification.
- SPEC-003: Use Cases and User Journeys.

All domain entities must map to the relevant SRS data requirements and use cases.

The implementation must maintain a traceability relationship between:

- Domain entity.
- Owning service.
- Database schema.
- Migration.
- API contract.
- Test scenario.
- Acceptance criterion.

## 19. Dependencies on Subsequent Specifications

| Specification | Responsibility |
|---|---|
| SPEC-005 | System Architecture |
| SPEC-006 | Service Boundaries |
| SPEC-007 | Data Architecture and ERD (Physical DDL & Migrations) |
| SPEC-008 | Public API and Internal API Contracts |
| SPEC-010 | Python AI Engine Design |
| SPEC-011 | LangGraph Investigation Workflow |
| SPEC-012 | Evidence and Hypothesis Models |
| SPEC-013 | Observability Integration Design |
| SPEC-014 | Frontend UX and Design Specification |
| SPEC-016 | Security and Threat Model |
| SPEC-017 | Testing and AI Evaluation |

## 20. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-06 | Initial domain model and data architecture specification. |
| 1.1 | 2026-12-07 | Applied SPEC-004 review fixes (H-01–H-05, M-01–M-06, L-01–L-02): added AuditEvent, InvestigationEvent, InvestigationIteration, ModelUsage, EvaluationScenario/Result, InvestigationDispatch details, secret-resolution contract, checkpoint role ownership, and aligned SPEC-005+ index. |