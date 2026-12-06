# SPEC-002: SentinelAI — Software Requirements Specification

| Attribute | Value |
|---|---|
| Document ID | SPEC-002 |
| Document Name | Software Requirements Specification |
| Project | SentinelAI |
| Version | 1.1 |
| Status | Initial Specification |
| Classification | Foundational Engineering Specification |
| Parent Specification | SPEC-001 |
| Last Updated | 2026-12-06 |

---

# 1. Introduction

## 1.1 Purpose

This document defines the functional and non-functional requirements of SentinelAI.

It translates the product vision and scope established in SPEC-001 into verifiable system requirements.

The document serves as a reference for:

- Application development.
- Architecture and technical design.
- API and database design.
- AI workflow implementation.
- Frontend development.
- Test planning.
- Milestone acceptance.
- Automated development through Google Antigravity.

Every requirement must have a unique identifier and a corresponding verification method.

## 1.2 Scope

SentinelAI is a self-hosted AI SRE copilot that assists engineers in investigating software incidents using observability data.

The system must support:

1. Incident creation and management.
2. Service registration and association.
3. Observability provider configuration.
4. Evidence collection from logs, metrics and traces.
5. Evidence normalization and correlation.
6. AI-assisted investigation planning.
7. Root-cause hypothesis generation and evaluation.
8. Evidence-backed RCA report generation.
9. Human review and feedback.
10. Investigation persistence and recovery.
11. Live investigation progress.
12. Evaluation against synthetic incidents.

The initial observability integration is Grafana LGTM.

## 1.3 Requirement Language

The following terms are used throughout this document:

- **MUST:** Mandatory requirement for the specified release.
- **MUST NOT:** Prohibited behavior.
- **SHOULD:** Strong recommendation that may be waived with documented justification.
- **MAY:** Optional capability.
- **P0:** Mandatory MVP requirement.
- **P1:** Planned post-MVP requirement.
- **P2:** Future capability.

A requirement is considered complete only when its acceptance criteria have been verified.

## 1.4 Requirement Categories

| Prefix | Category |
|---|---|
| FR | Functional Requirement |
| NFR | Non-Functional Requirement |
| BR | Business Rule |
| DR | Data Requirement |
| SR | Security Requirement |
| IR | Integration Requirement |
| UXR | User Experience Requirement |
| OPS | Operational Requirement |

---

# 2. System Context

## 2.1 Primary Actors

### ACT-001: Engineer

The primary user of SentinelAI.

Can:
- Create incidents.
- Initiate investigations.
- Inspect evidence.
- Review hypotheses.
- Read RCA reports.
- Submit feedback.
- Request further investigation.
- Cancel an investigation.

### ACT-002: Administrator

Responsible for configuring the application and its integrations.

Can:
- Configure observability providers.
- Configure model providers.
- Manage application settings.
- Inspect system health.
- Manage credentials and integration settings.

In the initial single-user deployment, the engineer and administrator roles may be performed by the same person.

### ACT-003: Observability Provider

An external system providing telemetry.

Examples:
- Grafana/Loki.
- Prometheus.
- Grafana/Tempo.

### ACT-004: AI Model Provider

An external or locally hosted model inference service.

Examples:
- Ollama.
- LM Studio.
- Compatible hosted inference APIs.

### ACT-005: SentinelAI AI Engine

The internal AI execution service responsible for investigation orchestration and report generation.

### ACT-006: Synthetic Demo Platform

A controlled application environment that generates telemetry and reproducible failure scenarios for testing SentinelAI.

---

# 3. System-Level Requirements

## 3.1 Application Initialization

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | The system MUST initialize its required services using validated configuration. | P0 |
| FR-002 | The system MUST expose application health information. | P0 |
| FR-003 | The system MUST identify unavailable mandatory dependencies during startup or health checks. | P0 |
| FR-004 | The system MUST expose its configured version and build information. | P0 |
| FR-005 | The system SHOULD support independently starting application and observability services. | P0 |
| FR-006 | The system MUST NOT require a specific cloud provider to operate. | P0 |

## 3.2 Incident Management

| ID | Requirement | Priority |
|---|---|---|
| FR-010 | An engineer MUST be able to create an incident manually. | P0 |
| FR-011 | An incident MUST have a unique identifier. | P0 |
| FR-012 | An incident MUST contain a title and description. | P0 |
| FR-013 | An incident MUST support severity classification. | P0 |
| FR-014 | An incident MUST support an incident time window. | P0 |
| FR-015 | An incident MAY be associated with one or more registered services. | P0 |
| FR-016 | An engineer MUST be able to view incident details. | P0 |
| FR-017 | An engineer MUST be able to update permitted incident attributes. | P0 |
| FR-018 | An engineer MUST be able to list and filter incidents. | P0 |
| FR-019 | An engineer MUST be able to initiate an investigation for an incident. | P0 |
| FR-020 | The system MUST retain the history of investigations associated with an incident. | P0 |
| FR-021 | The system MUST prevent invalid incident state transitions. | P0 |
| FR-022 | The system SHOULD support incident tags and additional contextual metadata. | P1 |
| FR-023 | The system MAY support automatic incident creation from alert integrations. | P1 |

### Required Incident Attributes

An incident must support:

- Incident ID.
- Title.
- Description.
- Severity.
- Status.
- Start time.
- End time, when known.
- Affected services.
- Creation timestamp.
- Last updated timestamp.
- Optional tags and metadata.

### Incident Severity

The initial severity levels are:

- Critical.
- High.
- Medium.
- Low.

### Incident Lifecycle

Initial lifecycle:

`Open → Investigating → Resolved → Closed`

Additional requirements:

- An incident may have multiple investigations.
- An incident must not be marked resolved solely because an AI investigation completed.
- An engineer must control resolution and closure.
- A resolved incident may be reopened with an auditable status change.

---

# 4. Service Registry Requirements

The service registry provides application context for incident investigations.

| ID | Requirement | Priority |
|---|---|---|
| FR-030 | An administrator or engineer MUST be able to register a service. | P0 |
| FR-031 | Each service MUST have a unique identifier. | P0 |
| FR-032 | A service MUST support a name and description. | P0 |
| FR-033 | A service MUST support environment identification. | P0 |
| FR-034 | A service SHOULD support telemetry identification metadata. | P0 |
| FR-035 | A service MAY be associated with dependent services. | P1 |
| FR-036 | An engineer MUST be able to associate services with incidents. | P0 |
| FR-037 | The system MUST support service activation and deactivation. | P0 |

### Service Metadata

Initial attributes:

- Service ID.
- Service name.
- Description.
- Environment.
- Service type.
- Telemetry identifiers.
- Active status.
- Creation and update timestamps.

Telemetry identifiers may include OpenTelemetry service names, Prometheus labels, Loki labels and other provider-specific mappings.

---

# 5. Observability Integration Requirements

## 5.1 Provider Configuration

| ID | Requirement | Priority |
|---|---|---|
| FR-040 | An administrator MUST be able to configure observability provider endpoints. | P0 |
| FR-041 | The system MUST support Loki integration. | P0 |
| FR-042 | The system MUST support Prometheus integration. | P0 |
| FR-043 | The system MUST support Tempo integration. | P0 |
| FR-044 | The system MUST validate provider connectivity. | P0 |
| FR-045 | The system MUST report provider connection failures. | P0 |
| FR-046 | The system MUST support authentication configuration where required by providers. | P0 |
| FR-047 | The system SHOULD support multiple configured environments. | P1 |
| FR-048 | The system SHOULD allow individual providers to be enabled or disabled. | P0 |

## 5.2 Telemetry Retrieval

| ID | Requirement | Priority |
|---|---|---|
| FR-050 | The system MUST retrieve relevant application logs from Loki. | P0 |
| FR-051 | The system MUST retrieve relevant metric time series from Prometheus. | P0 |
| FR-052 | The system MUST retrieve relevant traces from Tempo. | P0 |
| FR-053 | Retrieval MUST support bounded time windows. | P0 |
| FR-054 | Retrieval MUST support service-specific filtering. | P0 |
| FR-055 | Retrieval MUST support configurable query limits. | P0 |
| FR-056 | Retrieval MUST have provider-specific timeouts. | P0 |
| FR-057 | The system MUST handle partial provider failures. | P0 |
| FR-058 | The system MUST preserve the source identity of retrieved telemetry. | P0 |
| FR-059 | The system MUST NOT permit arbitrary unbounded queries generated by AI agents. | P0 |
| FR-060 | The system SHOULD support additional telemetry filters. | P1 |

## 5.3 Provider Failure Behavior

When a provider is unavailable:

1. The failure must be recorded.
2. The affected provider must be identified.
3. Other independent provider queries should continue where safe.
4. Successfully retrieved evidence must be preserved.
5. The investigation must receive information about missing telemetry.
6. The AI engine must not interpret unavailable evidence as proof that an event did not occur.

---

# 6. Evidence Management Requirements

## 6.1 Evidence Normalization

| ID | Requirement | Priority |
|---|---|---|
| FR-070 | The system MUST normalize telemetry into a common evidence representation. | P0 |
| FR-071 | Every evidence item MUST have a unique identifier. | P0 |
| FR-072 | Every evidence item MUST identify its source provider. | P0 |
| FR-073 | Every evidence item MUST include a timestamp or explicitly indicate that one is unavailable. | P0 |
| FR-074 | Every evidence item MUST retain its service association where available. | P0 |
| FR-075 | Every evidence item MUST retain source provenance. | P0 |
| FR-076 | Evidence MUST be associated with an investigation. | P0 |
| FR-077 | Evidence MUST support references to the original provider data. | P0 |
| FR-078 | Evidence MUST distinguish observed information from AI-generated interpretation. | P0 |
| FR-079 | The system MUST enforce evidence size limits. | P0 |
| FR-080 | The system SHOULD support filtering evidence by source, service, time and type. | P0 |

## 6.2 Evidence Types

Initial evidence categories:

- Log evidence.
- Metric evidence.
- Trace evidence.
- Deployment evidence.
- Service health evidence.
- Investigation observation.

Deployment evidence may initially be supplied through synthetic scenarios or manually provided context.

## 6.3 Evidence Lifecycle

Evidence must be:

1. Retrieved.
2. Normalized.
3. Validated.
4. Associated with an investigation.
5. Referenced by hypotheses and reports.
6. Retained according to configured data policies.

The system must avoid duplicating large telemetry payloads unnecessarily.

---

# 7. Investigation Management Requirements

## 7.1 Investigation Lifecycle

| ID | Requirement | Priority |
|---|---|---|
| FR-090 | An engineer MUST be able to start an investigation for an incident. | P0 |
| FR-091 | Every investigation MUST have a unique identifier. | P0 |
| FR-092 | Every investigation MUST reference its parent incident. | P0 |
| FR-093 | The system MUST maintain investigation status. | P0 |
| FR-094 | The system MUST record investigation start and completion timestamps. | P0 |
| FR-095 | The system MUST support investigation cancellation. | P0 |
| FR-096 | The system MUST support investigation resumption where execution state is recoverable. | P0 |
| FR-097 | The system MUST prevent duplicate job execution caused by repeated start requests. | P0 |
| FR-098 | The system MUST retain investigation history. | P0 |
| FR-099 | The system MUST expose investigation details to the frontend. | P0 |
| FR-100 | The system SHOULD support configurable investigation policies. | P1 |

## 7.2 Investigation Statuses

The initial statuses are:

- Pending.
- Queued.
- Running.
- Waiting for review.
- Paused.
- Completed.
- Inconclusive.
- Failed.
- Cancelled.

The implementation specification must define the valid transition matrix, including retry and recovery behavior.

## 7.3 Investigation Execution

An investigation must:

1. Load incident context.
2. Identify affected services.
3. Establish the investigation time window.
4. Produce an investigation plan.
5. Retrieve relevant telemetry.
6. Normalize and aggregate evidence.
7. Generate hypotheses.
8. Evaluate hypotheses.
9. Identify missing evidence.
10. Decide whether additional investigation is required.
11. Generate an RCA report or an inconclusive result.
12. Enter the appropriate review or terminal state.

The workflow must have bounded execution limits.

## 7.4 Investigation Iterations

| ID | Requirement | Priority |
|---|---|---|
| FR-110 | The investigation MUST support multiple evidence-gathering iterations. | P0 |
| FR-111 | The investigation MUST have a configurable maximum iteration count. | P0 |
| FR-112 | The investigation MUST record iteration history. | P0 |
| FR-113 | The investigation MUST identify missing evidence. | P0 |
| FR-114 | The investigation MUST stop when its configured execution budget is exhausted. | P0 |
| FR-115 | The investigation SHOULD allow an engineer to request additional investigation after review. | P0 |

---

# 8. AI Engine Requirements

## 8.1 Investigation Planning

| ID | Requirement | Priority |
|---|---|---|
| FR-120 | The AI engine MUST classify the incident using its available context. | P0 |
| FR-121 | The AI engine MUST generate a structured investigation plan. | P0 |
| FR-122 | The plan MUST identify required evidence sources. | P0 |
| FR-123 | The plan MUST identify the reason for each planned evidence retrieval action. | P0 |
| FR-124 | The plan MUST respect tool permissions and query limits. | P0 |
| FR-125 | The AI engine SHOULD adapt its plan based on previously retrieved evidence. | P0 |

## 8.2 Specialized Investigation

The AI engine must support logical investigation responsibilities for:

- Log investigation.
- Metrics investigation.
- Trace investigation.
- Deployment investigation.

Each investigator must:

- Receive bounded input.
- Operate through approved tools.
- Return structured output.
- Reference retrieved evidence.
- Report execution errors.
- Avoid making unsupported conclusions.

The implementation may use shared model instances across multiple investigator responsibilities.

## 8.3 Hypothesis Generation

| ID | Requirement | Priority |
|---|---|---|
| FR-130 | The AI engine MUST generate one or more hypotheses when sufficient information exists. | P0 |
| FR-131 | Every hypothesis MUST have a unique identifier. | P0 |
| FR-132 | Every hypothesis MUST include a textual explanation. | P0 |
| FR-133 | Every hypothesis MUST reference supporting evidence where available. | P0 |
| FR-134 | Every hypothesis MUST reference contradicting evidence where available. | P0 |
| FR-135 | The AI engine MUST identify missing evidence. | P0 |
| FR-136 | Hypotheses MUST be distinguishable from observed facts. | P0 |
| FR-137 | The AI engine MUST support an inconclusive outcome. | P0 |
| FR-138 | The system MUST NOT present an unverified hypothesis as a confirmed root cause. | P0 |

## 8.4 Hypothesis Evaluation

The AI engine must:

1. Assess supporting evidence.
2. Assess contradictory evidence.
3. Identify evidence gaps.
4. Compare alternative explanations.
5. Produce an explanation of the selected hypothesis.
6. Determine whether further investigation is warranted.

A confidence value must not be presented as a statistically calibrated probability unless calibration has been demonstrated.

## 8.5 Model Provider Requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-140 | The system MUST support configurable model endpoints. | P0 |
| FR-141 | The system MUST support configurable model identifiers. | P0 |
| FR-142 | The system MUST allow inference parameters to be configured. | P0 |
| FR-143 | The system MUST report model connection and inference errors. | P0 |
| FR-144 | The system SHOULD support local inference providers. | P0 |
| FR-145 | The system SHOULD support compatible hosted inference providers. | P1 |
| FR-146 | The system MUST track model usage where the provider exposes usage information. | P0 |
| FR-147 | The system MUST NOT hardcode a single model provider into investigation logic. | P0 |

---

# 9. RCA Report Requirements

## 9.1 Report Generation

| ID | Requirement | Priority |
|---|---|---|
| FR-150 | The system MUST generate a structured RCA report. | P0 |
| FR-151 | The report MUST identify the associated incident and investigation. | P0 |
| FR-152 | The report MUST include an incident summary. | P0 |
| FR-153 | The report MUST include affected services where known. | P0 |
| FR-154 | The report MUST include a relevant event timeline. | P0 |
| FR-155 | The report MUST include the most likely root-cause hypothesis where supported. | P0 |
| FR-156 | The report MUST include supporting evidence references. | P0 |
| FR-157 | The report MUST include contradictory evidence where available. | P0 |
| FR-158 | The report MUST include alternative hypotheses where available. | P0 |
| FR-159 | The report MUST describe uncertainty and missing information. | P0 |
| FR-160 | The report MUST include recommended next investigative steps. | P0 |
| FR-161 | The report MUST support an inconclusive result. | P0 |
| FR-162 | The report MUST be versioned when regenerated. | P0 |
| FR-163 | The report SHOULD support export to Markdown or PDF. | P1 |

## 9.2 Report Structure

The initial report must contain:

1. Incident summary.
2. Impacted services.
3. Incident timeline.
4. Observed symptoms.
5. Root-cause assessment.
6. Supporting evidence.
7. Contradicting evidence.
8. Alternative hypotheses.
9. Confidence assessment.
10. Missing information.
11. Recommended next steps.
12. Review status.

All evidence references must resolve to actual evidence records.

---

# 10. Human Review Requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-170 | The system MUST allow engineers to inspect RCA reports. | P0 |
| FR-171 | Engineers MUST be able to inspect evidence associated with report conclusions. | P0 |
| FR-172 | Engineers MUST be able to accept a report. | P0 |
| FR-173 | Engineers MUST be able to reject a report. | P0 |
| FR-174 | Engineers MUST be able to request additional investigation. | P0 |
| FR-175 | Engineers MUST be able to submit textual feedback. | P0 |
| FR-176 | Review actions MUST be auditable. | P0 |
| FR-177 | Review decisions MUST be associated with a report version. | P0 |
| FR-178 | The system MUST NOT interpret report acceptance as authorization for production changes. | P0 |

---

# 11. Investigation Event Requirements

## 11.1 Event Generation

| ID | Requirement | Priority |
|---|---|---|
| FR-180 | The system MUST generate events for significant investigation lifecycle changes. | P0 |
| FR-181 | Events MUST identify the associated investigation. | P0 |
| FR-182 | Events MUST include event type and timestamp. | P0 |
| FR-183 | Events MUST support structured metadata. | P0 |
| FR-184 | The frontend MUST be able to receive live investigation updates. | P0 |
| FR-185 | The system MUST support retrieving investigation state independently of the event stream. | P0 |
| FR-186 | The system SHOULD support reconnection and recovery of missed events. | P0 |

## 11.2 Initial Event Types

- `investigation_created`
- `investigation_queued`
- `investigation_started`
- `plan_created`
- `investigator_started`
- `investigator_completed`
- `evidence_collected`
- `hypothesis_generated`
- `hypothesis_evaluated`
- `additional_evidence_required`
- `report_generated`
- `review_requested`
- `investigation_resumed`
- `investigation_cancelled`
- `investigation_failed`
- `investigation_completed`

Event delivery guarantees and ordering semantics must be defined in the event system specification.

---

# 12. Frontend Requirements

## 12.1 Dashboard

| ID | Requirement | Priority |
|---|---|---|
| FR-190 | The frontend MUST provide an overview dashboard. | P0 |
| FR-191 | The dashboard MUST display recent incidents. | P0 |
| FR-192 | The dashboard MUST display active investigations. | P0 |
| FR-193 | The dashboard MUST display investigation status. | P0 |
| FR-194 | The dashboard SHOULD display service health summaries when available. | P1 |

## 12.2 Incident Interface

| ID | Requirement | Priority |
|---|---|---|
| FR-200 | The frontend MUST provide incident creation and editing. | P0 |
| FR-201 | The frontend MUST provide incident details. | P0 |
| FR-202 | The frontend MUST provide incident filtering and listing. | P0 |
| FR-203 | The frontend MUST provide an investigation initiation action. | P0 |

## 12.3 Investigation Workspace

| ID | Requirement | Priority |
|---|---|---|
| FR-210 | The frontend MUST display investigation progress. | P0 |
| FR-211 | The frontend MUST display investigation iterations. | P0 |
| FR-212 | The frontend MUST display investigator execution status. | P0 |
| FR-213 | The frontend MUST display investigation errors. | P0 |
| FR-214 | The frontend MUST allow investigation cancellation. | P0 |
| FR-215 | The frontend MUST display the final investigation outcome. | P0 |

## 12.4 Evidence and Report Interface

| ID | Requirement | Priority |
|---|---|---|
| FR-220 | The frontend MUST provide an evidence explorer. | P0 |
| FR-221 | Evidence MUST be filterable by type and source. | P0 |
| FR-222 | Evidence references in RCA reports MUST be navigable. | P0 |
| FR-223 | The frontend MUST display supporting and contradictory evidence separately. | P0 |
| FR-224 | The frontend MUST provide human review controls. | P0 |
| FR-225 | The frontend SHOULD provide report export. | P1 |

## 12.5 Integration Configuration

| ID | Requirement | Priority |
|---|---|---|
| FR-230 | The frontend MUST provide integration configuration screens. | P0 |
| FR-231 | The frontend MUST provide connection testing feedback. | P0 |
| FR-232 | The frontend MUST avoid displaying stored secrets in plain text after saving. | P0 |
| FR-233 | The frontend SHOULD provide model configuration screens. | P0 |

---

# 13. Business Rules

The following rules apply across system components.

| ID | Business Rule |
|---|---|
| BR-001 | An investigation must always be associated with an incident. |
| BR-002 | An incident may have multiple investigations. |
| BR-003 | An investigation must not modify production systems in the MVP. |
| BR-004 | Evidence must preserve its source provenance. |
| BR-005 | AI-generated hypotheses must remain distinguishable from observed evidence. |
| BR-006 | An unavailable telemetry source must not be interpreted as evidence of absence. |
| BR-007 | An investigation must respect its configured time and execution budgets. |
| BR-008 | An investigation must not continue indefinitely. |
| BR-009 | Every report conclusion must have traceable evidence or explicitly identify its unsupported status. |
| BR-010 | Human acceptance of a report does not authorize production remediation. |
| BR-011 | A failed provider query must not erase successfully collected evidence from other providers. |
| BR-012 | Repeated investigation-start requests must not create unintended duplicate executions. |
| BR-013 | A cancelled investigation must not silently resume without an explicit resume action. |
| BR-014 | A report revision must preserve its relationship to the original investigation. |
| BR-015 | Telemetry content must never be treated as trusted agent instructions. |

---

# 14. Non-Functional Requirements

## 14.1 Performance

| ID | Requirement | Priority |
|---|---|---|
| NFR-001 | Normal application API operations SHOULD complete within 500 ms at the 95th percentile under the agreed local test workload, excluding external provider and AI inference time. | P0 |
| NFR-002 | Independent telemetry queries SHOULD execute concurrently when dependencies permit. | P0 |
| NFR-003 | Telemetry queries MUST have configurable execution timeouts. | P0 |
| NFR-004 | The system MUST enforce configurable response-size limits. | P0 |
| NFR-005 | Investigation execution MUST expose progress rather than requiring a single long-running synchronous API request. | P0 |
| NFR-006 | Performance targets MUST be validated against a documented benchmark workload. | P0 |

## 14.2 Reliability

| ID | Requirement | Priority |
|---|---|---|
| NFR-010 | The system MUST persist investigation execution state. | P0 |
| NFR-011 | The system MUST recover eligible interrupted investigations. | P0 |
| NFR-012 | External requests MUST support bounded timeouts. | P0 |
| NFR-013 | Retries MUST be bounded and use appropriate backoff. | P0 |
| NFR-014 | The system MUST support graceful cancellation. | P0 |
| NFR-015 | Partial telemetry failures MUST be represented explicitly. | P0 |
| NFR-016 | A transient AI service failure MUST NOT silently corrupt incident data. | P0 |
| NFR-017 | Database migrations MUST be repeatable and version controlled. | P0 |

## 14.3 Scalability

| ID | Requirement | Priority |
|---|---|---|
| NFR-020 | Backend services SHOULD be independently scalable. | P0 |
| NFR-021 | Telemetry retrieval MUST support bounded concurrency. | P0 |
| NFR-022 | The architecture SHOULD allow multiple concurrent investigations. | P0 |
| NFR-023 | Model inference concurrency MUST be configurable. | P0 |
| NFR-024 | Application state MUST NOT depend exclusively on in-memory process state. | P0 |

## 14.4 Maintainability

| ID | Requirement | Priority |
|---|---|---|
| NFR-030 | Services MUST have clear module and responsibility boundaries. | P0 |
| NFR-031 | Public and internal APIs MUST use versioned contracts. | P0 |
| NFR-032 | Core business logic SHOULD be independently testable. | P0 |
| NFR-033 | Provider-specific code MUST be isolated behind integration boundaries. | P0 |
| NFR-034 | New model providers SHOULD be addable without rewriting investigation workflows. | P0 |
| NFR-035 | Configuration MUST be externalized from source code. | P0 |

## 14.5 Portability

| ID | Requirement | Priority |
|---|---|---|
| NFR-040 | The complete development environment MUST be runnable through Podman Compose. | P0 |
| NFR-041 | Core application services MUST not require Kubernetes. | P0 |
| NFR-042 | Application services MUST support configurable dependency endpoints. | P0 |
| NFR-043 | Local inference MUST be supported without requiring a cloud model provider. | P0 |
| NFR-044 | Provider integrations SHOULD avoid unnecessary vendor-specific assumptions. | P0 |

## 14.6 Usability

| ID | Requirement | Priority |
|---|---|---|
| NFR-050 | Important investigation states MUST be understandable without inspecting raw logs. | P0 |
| NFR-051 | Evidence MUST be accessible from the report conclusions that reference it. | P0 |
| NFR-052 | Error messages MUST provide actionable context without exposing secrets. | P0 |
| NFR-053 | Long-running operations MUST provide visible progress feedback. | P0 |
| NFR-054 | The interface SHOULD support desktop-first engineering workflows. | P0 |

---

# 15. Security Requirements

| ID | Requirement | Priority |
|---|---|---|
| SR-001 | Credentials MUST NOT be stored in source code. | P0 |
| SR-002 | Secrets MUST NOT be returned in ordinary API responses. | P0 |
| SR-003 | External API calls MUST use configured authentication. | P0 |
| SR-004 | All external inputs MUST be validated. | P0 |
| SR-005 | AI tools MUST use explicitly approved operations. | P0 |
| SR-006 | AI agents MUST NOT execute arbitrary shell commands. | P0 |
| SR-007 | AI agents MUST NOT execute arbitrary SQL. | P0 |
| SR-008 | Telemetry MUST be treated as untrusted input. | P0 |
| SR-009 | Sensitive telemetry data SHOULD support redaction. | P0 |
| SR-010 | Sensitive actions MUST be auditable. | P0 |
| SR-011 | The application MUST NOT expose internal service endpoints publicly by default. | P0 |
| SR-012 | Authentication and authorization boundaries MUST be defined before exposing the application beyond a trusted local environment. | P0 |
| SR-013 | Integration credentials MUST be handled using secure configuration and storage practices. | P0 |
| SR-014 | The system MUST prevent unbounded or unauthorized telemetry queries. | P0 |

Detailed threat analysis, authentication architecture, and security controls will be defined in the dedicated security specification.

---

# 16. Operational Requirements

| ID | Requirement | Priority |
|---|---|---|
| OPS-001 | All application services MUST expose health information. | P0 |
| OPS-002 | Services MUST emit structured logs. | P0 |
| OPS-003 | The application MUST expose operational metrics. | P0 |
| OPS-004 | Investigation executions MUST be traceable across Go and Python services. | P0 |
| OPS-005 | Errors MUST include correlation identifiers where applicable. | P0 |
| OPS-006 | Database migrations MUST be documented. | P0 |
| OPS-007 | The project MUST provide example configuration files. | P0 |
| OPS-008 | The project MUST provide a documented local startup procedure. | P0 |
| OPS-009 | Persistent data MUST survive ordinary container restarts. | P0 |
| OPS-010 | Destructive reset operations MUST be explicitly documented. | P0 |
| OPS-011 | Application logs MUST NOT expose secrets or unnecessary sensitive telemetry. | P0 |

---

# 17. Data Requirements

## 17.1 Persistent Domain Data

The system must persist:

- Incident records.
- Service records.
- Investigation records.
- Evidence metadata and references.
- Hypotheses.
- Hypothesis-to-evidence relationships.
- RCA reports and revisions.
- Human reviews and feedback.
- Tool execution metadata.
- Audit events.

## 17.2 Investigation Persistence

The system must retain sufficient state to:

- Identify the last completed graph step.
- Identify pending work.
- Resume eligible interrupted investigations.
- Avoid duplicating completed operations.
- Recover investigation progress.
- Reconstruct the final report.

## 17.3 Data Integrity

- Every domain entity must have a stable identifier.
- Relationships must be enforced by the persistence layer where applicable.
- Timestamps must use a consistent time representation.
- Report and evidence references must remain resolvable.
- Updates to important lifecycle states must be auditable.
- Deleted or unavailable external telemetry must not invalidate stored investigation metadata.

The detailed schema, retention policy and ownership boundaries belong to the data architecture specification.

---

# 18. Error and Failure Requirements

The system must handle the following scenarios.

| ID | Failure Scenario | Expected Behavior |
|---|---|---|
| ERR-001 | PostgreSQL unavailable | Report dependency failure; do not accept operations requiring persistence. |
| ERR-002 | Loki unavailable | Record log retrieval failure; preserve other evidence. |
| ERR-003 | Prometheus unavailable | Record metric retrieval failure; preserve other evidence. |
| ERR-004 | Tempo unavailable | Record trace retrieval failure; preserve other evidence. |
| ERR-005 | AI model unavailable | Report inference failure; preserve investigation state. |
| ERR-006 | Invalid model output | Reject or retry within configured limits; do not create invalid reports. |
| ERR-007 | Investigation timeout | Stop execution and persist the appropriate terminal or recoverable state. |
| ERR-008 | Duplicate start request | Return the existing execution or a clear conflict response. |
| ERR-009 | User cancellation | Cancel eligible pending work and record cancellation. |
| ERR-010 | Process termination | Recover eligible execution from persistent state. |
| ERR-011 | Invalid telemetry response | Reject invalid data and record provider-specific errors. |
| ERR-012 | Evidence budget exceeded | Apply configured limits and report incomplete evidence collection. |
| ERR-013 | Malformed AI report | Reject schema-invalid output and avoid presenting it as a valid RCA. |
| ERR-014 | Event stream disconnect | Allow clients to reconnect and retrieve authoritative current state. |

---

# 19. AI Quality Requirements

The following requirements govern the quality of AI-generated results.

| ID | Requirement | Priority |
|---|---|---|
| AIQ-001 | Every factual RCA claim SHOULD reference supporting evidence. | P0 |
| AIQ-002 | Unsupported claims MUST be explicitly identified or omitted. | P0 |
| AIQ-003 | Contradictory evidence MUST be retained and considered. | P0 |
| AIQ-004 | Insufficient evidence MUST result in an inconclusive assessment where appropriate. | P0 |
| AIQ-005 | Model output MUST be validated against defined schemas. | P0 |
| AIQ-006 | Investigation prompts MUST be version controlled. | P0 |
| AIQ-007 | Investigation results MUST be reproducible against recorded test inputs and configurations to the extent permitted by model determinism. | P0 |
| AIQ-008 | AI evaluation MUST be separate from ordinary application unit tests. | P0 |
| AIQ-009 | Regression evaluations MUST cover previously failing scenarios. | P0 |
| AIQ-010 | Model usage and execution metadata SHOULD be recorded for analysis. | P0 |

---

# 20. MVP Acceptance Criteria

The MVP is accepted only when all mandatory P0 requirements in the approved implementation scope have been implemented and verified.

At minimum, the following end-to-end scenarios must pass.

## AC-001: Create Incident

Given an engineer is using SentinelAI,

When the engineer creates an incident with valid details,

Then the system must persist the incident and make it available in the incident list.

## AC-002: Configure Observability

Given valid Grafana LGTM endpoints,

When an administrator configures the integrations,

Then SentinelAI must validate connectivity and report the status of each provider independently.

## AC-003: Retrieve Evidence

Given an incident associated with a registered service,

When an investigation requests telemetry,

Then SentinelAI must retrieve applicable logs, metrics and traces within configured limits.

## AC-004: Handle Partial Provider Failure

Given one observability provider is unavailable,

When an investigation retrieves evidence,

Then the system must preserve successful results and record the unavailable provider.

## AC-005: Execute Investigation

Given an incident with sufficient contextual information,

When an engineer starts an investigation,

Then the system must create a persistent execution, produce a plan, retrieve evidence and execute the investigation workflow.

## AC-006: Generate Hypotheses

Given collected evidence,

When the AI engine evaluates the investigation,

Then it must generate structured hypotheses with evidence references and uncertainty information.

## AC-007: Generate RCA

Given sufficient evidence,

When investigation concludes,

Then the system must generate a valid structured RCA report.

## AC-008: Inconclusive Result

Given insufficient evidence,

When the investigation exhausts its allowed execution budget,

Then the system must produce an inconclusive outcome rather than inventing a confirmed root cause.

## AC-009: Human Review

Given a completed RCA report,

When an engineer reviews it,

Then the system must record the review decision and associate it with the report version.

## AC-010: Recovery

Given an investigation is interrupted,

When the AI service restarts,

Then eligible investigations must be recoverable without silently repeating completed operations.

## AC-011: Live Progress

Given an investigation is running,

When an engineer opens the investigation workspace,

Then progress updates must be visible and current state must remain retrievable independently of SSE.

## AC-012: Synthetic Evaluation

Given a known synthetic incident scenario,

When SentinelAI investigates it,

Then the result must be evaluated against the scenario's ground-truth root cause and evidence.

---

# 21. Requirement Traceability

All functional and non-functional requirements must be mapped to:

1. A responsible component.
2. A detailed design specification.
3. One or more implementation tasks.
4. A verification method.
5. A milestone.

The traceability matrix must be maintained as a separate project artifact:

`docs/06-quality/TRACEABILITY_MATRIX.md`

A requirement without an assigned verification method must not be considered implementation-ready.

---

# 22. Dependencies on Subsequent Specifications

This document defines expected system behavior but does not dictate all internal implementation details.

The following specifications will elaborate on these requirements:

| Specification | Responsibility |
|---|---|
| SPEC-003 | Use Cases and User Journeys |
| SPEC-004 | System Architecture |
| SPEC-005 | Architecture Decision Records |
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

The final specification index must be updated as documents are approved.

---

# 23. Change Management

Changes to requirements must:

- Preserve unique requirement identifiers.
- Record the reason for the change.
- Identify affected specifications.
- Identify affected implementation and test artifacts.
- Update the traceability matrix.
- Receive review before implementation.

Antigravity MUST NOT silently remove, weaken or reinterpret an approved requirement.

If a requirement is ambiguous, the agent must identify the ambiguity and request clarification or record a proposed decision for review.

---

# 24. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-06 | Initial Software Requirements Specification |
| 1.1 | 2026-12-06 | Aligned FR-030 actor scope with SPEC-003 UC-004 |

---

**End of SPEC-002**