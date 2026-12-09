# SPEC-007: Evidence, Hypothesis and RCA Data Contracts

| Field | Value |
|---|---|
| Document ID | SPEC-007 |
| Title | Evidence, Hypothesis and RCA Data Contracts |
| Version | 1.1 |
| Status | Updated Specification |
| Parent specifications | SPEC-001 through SPEC-006 |
| Owner | SentinelAI Architecture |
| Target path | `docs/02-ai-engine/data-contracts.md` |
| Last updated | 2026-12-08 |

---

## 1. Purpose

This specification defines the canonical data contracts used by SentinelAI for evidence collection, evidence normalization, hypothesis generation, hypothesis evaluation, RCA reporting, and human review.

The contracts establish a consistent representation of investigation data across:

- Go backend.
- Python AI Engine.
- LangGraph workflow.
- Observability adapters.
- PostgreSQL persistence.
- Frontend application.
- Future integrations.

The objective is to ensure that all investigation conclusions are traceable to structured evidence and that data exchanged between components has predictable semantics.

## 2. Scope

### 2.1 In scope

This specification defines:

1. Common contract conventions.
2. Evidence data model.
3. Evidence provenance and source metadata.
4. Investigator task result contracts.
5. Evidence retrieval result contracts.
6. Evidence aggregation contracts.
7. Hypothesis data model.
8. Hypothesis evaluation contracts.
9. Missing-evidence contracts.
10. RCA report contracts.
11. Human review contracts.
12. Investigation summary contracts.
13. Validation and integrity rules.
14. Versioning and compatibility.
15. JSON Schema organization.
16. Contract testing and acceptance criteria.

### 2.2 Out of scope

- Database physical schema and migrations.
- LangGraph workflow implementation.
- Public REST API endpoint definitions.
- Internal HTTP endpoint definitions.
- SSE event payload definitions.
- Frontend component implementation.
- Authentication and authorization implementation.
- Observability provider query implementation.
- Model prompt design.

These are addressed by other specifications.

## 3. Contract Design Principles

All contracts must follow these principles.

### 3.1 Explicit structure

Data must use typed, documented fields rather than loosely structured dictionaries or arbitrary LLM-generated JSON.

### 3.2 Evidence provenance

Every evidence item must retain information about its source, retrieval time, relevant time range, and originating investigation task.

### 3.3 Evidence and conclusions are separate

An evidence item represents an observation or derived measurement.

A hypothesis represents a possible explanation.

An RCA report represents a structured assessment based on the available evidence.

These must never be treated as interchangeable entities.

### 3.4 Referential integrity

Hypotheses must reference valid evidence IDs. Reports must reference valid hypothesis and evidence IDs.

### 3.5 Bounded payloads

Large telemetry payloads must not be embedded in ordinary API responses or LangGraph checkpoints.

### 3.6 Model independence

Contracts must not contain provider-specific LLM response structures.

### 3.7 Compatibility

Contracts must be versioned and validated independently of the internal Python and Go implementation.

### 3.8 Temporal consistency

All timestamps must use UTC ISO 8601 / RFC 3339 representation.

Example:

`2026-12-08T14:30:00Z`

### 3.9 Stable identity

Every persisted entity must have a stable identifier that survives workflow retries and report regeneration.

---

## 4. Common Contract Conventions

### 4.1 Naming

- JSON property names: `snake_case` (matching existing Python Pydantic contracts).
- Enum values: lowercase `snake_case`.
- Contract filenames: lowercase `kebab-case`.
- Schema filenames: descriptive names ending in `.schema.json`.
- Identifiers: UUIDs or deterministic prefixed string identifiers (e.g., `inv-...`, `loki-...`, `hyp-...`).
- Timestamps: UTC RFC 3339 strings.

### 4.2 Common metadata

Persisted contract entities should include the following metadata where applicable:

| Field | Type | Description |
|---|---|---|
| id | string / UUID | Unique entity identifier |
| schema_version | string | Contract schema version |
| created_at | datetime | Creation timestamp |
| updated_at | datetime | Last update timestamp |
| investigation_id | string / UUID | Associated investigation |
| incident_id | string / UUID | Associated incident |

Not every contract requires every field. For example, a nested investigator result may use task-level metadata rather than duplicate incident metadata.

### 4.3 Nullability

- Required fields must never be silently omitted.
- Optional fields should be omitted when unavailable.
- `null` must be used only when the contract explicitly allows it (declared as `["<type>", "null"]` in Draft 2020-12 JSON Schema).
- Empty arrays must represent an explicitly empty collection, not an unavailable result.
- Missing data must not be converted into zero, false, or an empty string.

### 4.4 Identifier conventions

The following logical identifiers are required:

| Entity | Identifier |
|---|---|
| Evidence | `evidence_id` |
| Investigation task | `task_id` |
| Investigation plan | `plan_id` |
| Hypothesis | `hypothesis_id` |
| Hypothesis evaluation | `evaluation_id` |
| Missing evidence item | `gap_id` |
| RCA report | `report_id` |
| Review | `review_id` |
| Evidence source | `source_id` |

IDs must remain stable across retries when they represent the same logical persisted entity.

---

## 5. Evidence Data Contract

### 5.1 Definition

Evidence is a normalized, traceable representation of information retrieved from an approved observability or operational source.

Evidence may represent:

- A log observation.
- A metric measurement.
- A trace or span observation.
- A deployment event.
- A service dependency observation.
- A derived measurement.
- Other explicitly supported operational observations.

Evidence must be stored independently of hypotheses and reports.

### 5.2 Evidence types

Initial supported evidence types:

| Type | Description |
|---|---|
| log | Application or infrastructure log observation |
| metric | Time-series measurement or derived metric observation |
| trace | Distributed trace or span observation |
| deployment | Deployment or configuration change observation |
| service_health | Service health check or availability observation |
| service_dependency | Service relationship or dependency observation |
| investigation_observation | AI investigation observation (distinct from raw telemetry) |
| derived | Computed observation based on other evidence |
| other | Explicitly supported future evidence category |

### 5.3 Evidence classification

Every evidence item must have a classification:

| Classification | Meaning |
|---|---|
| observed | Directly retrieved from a source |
| derived | Computed from one or more observed evidence items |

Interpretations and hypotheses must not be stored as observed evidence.

### 5.4 Evidence status

| Status | Meaning |
|---|---|
| available | Evidence was retrieved and validated |
| partial | Evidence was retrieved but incomplete |
| invalid | Evidence failed contract validation |
| unavailable | Evidence could not be retrieved |
| expired | Referenced source data is no longer available |

Unavailable and expired records should be retained as retrieval or lifecycle metadata where useful, but must not be represented as successful evidence.

### 5.5 Canonical evidence structure

The following is the logical contract:

```json
{
  "evidence_id": "loki-9f3a2c1b",
  "schema_version": "1.0",
  "investigation_id": "inv-001",
  "incident_id": "inc-001",
  "task_id": "task-001",
  "type": "log",
  "classification": "observed",
  "status": "available",
  "title": "Payment service timeout",
  "summary": "Timeout errors observed in payment service",
  "snippet": "ERROR timeout connecting to postgres after 5000ms",
  "redacted": true,
  "timestamp_available": true,
  "source": {
    "source_id": "src-loki-1",
    "provider": "loki",
    "provider_instance_id": "grafana-primary",
    "resource": "payment-service",
    "query_reference": "query-ref-123"
  },
  "time_range": {
    "start": "2026-12-08T10:00:00Z",
    "end": "2026-12-08T10:15:00Z"
  },
  "observed_at": "2026-12-08T10:10:00Z",
  "collected_at": "2026-12-08T10:16:00Z",
  "service": {
    "service_id": "svc-payment",
    "service_name": "payment-service",
    "environment": "production"
  },
  "attributes": {
    "severity": "error",
    "error_type": "timeout"
  },
  "payload_reference": {
    "storage_type": "database",
    "reference": "evidence-payload-ref-123",
    "content_type": "application/json",
    "content_hash": "sha256:example"
  },
  "related_evidence_ids": [],
  "quality": {
    "completeness": "partial",
    "limitations": [
      "Some log entries were unavailable"
    ]
  },
  "created_at": "2026-12-08T10:16:00Z"
}
```

Note: `snippet` is bounded to `<= 2000` characters (`SPEC-006 v1.1 §13.3`) and `redacted` indicates secret/PII scrubbing was applied. `service` is optional when an incident has zero associated services (`SPEC-003 v1.1 UC-005`).

This is illustrative. Production schemas must enforce valid UUIDs, timestamps, enums, and required fields.

### 5.6 Source metadata

The `source` object must identify where the evidence originated.

Required logical fields:

- Source identifier.
- Provider type.
- Provider instance identifier.
- Resource or telemetry origin.
- Query reference, where applicable.

Provider names must be extensible.

Initial providers may include:

- `loki`
- `prometheus`
- `tempo`
- `grafana`
- `opentelemetry`
- `internal`
- `synthetic`

Credentials, access tokens, passwords, and sensitive connection configuration must never be embedded in evidence records.

### 5.7 Time range

The `timeRange` object represents the time interval to which the evidence applies.

Rules:

- `start` must be earlier than or equal to `end`.
- Both values must use UTC timestamps.
- Point-in-time evidence may use identical start and end timestamps.
- Missing timestamps must be represented explicitly through documented optionality.
- Retrieval time must remain separate from observation time.

### 5.8 Payload references

Large raw evidence payloads must be stored separately.

The evidence contract should contain references rather than embedding unbounded raw data.

Payload storage may initially use PostgreSQL-backed storage or another explicitly approved storage mechanism.

Payload references must not expose arbitrary filesystem paths or unrestricted external URLs.

The exact storage implementation is defined in the persistence architecture.

### 5.9 Derived evidence

Derived evidence must identify its source evidence.

For example:

- A calculated error rate derived from metric observations.
- A latency comparison against a baseline.
- A correlation between deployment time and an error increase.

Rules:

- Derived evidence must use `classification: derived`.
- Source evidence IDs must be recorded.
- The derivation method must be documented.
- Units and calculation intervals must be preserved.
- Derived results must not be presented as directly observed measurements.

---

## 6. Evidence Retrieval Result Contract

### 6.1 Purpose

An investigator may successfully complete, partially complete, or fail to execute an evidence retrieval task.

The result contract must distinguish these outcomes.

### 6.2 Retrieval statuses

| Status | Meaning |
|---|---|
| completed | Retrieval completed successfully |
| partial | Some requested information was retrieved |
| empty | Retrieval succeeded but returned no matching records |
| failed | Retrieval failed |
| skipped | Retrieval was intentionally not executed |
| cancelled | Retrieval was cancelled |

An `empty` result is valid only when the provider confirms that the query completed successfully.

A timeout or unavailable provider must never return `empty`.

### 6.3 Contract

```json
{
  "taskId": "uuid",
  "investigationId": "uuid",
  "investigatorType": "log",
  "status": "partial",
  "startedAt": "2026-12-08T10:00:00Z",
  "completedAt": "2026-12-08T10:00:05Z",
  "evidenceIds": [
    "uuid"
  ],
  "retrieval": {
    "sourceId": "uuid",
    "queryReference": "query-ref-123",
    "requestedTimeRange": {
      "start": "2026-12-08T10:00:00Z",
      "end": "2026-12-08T10:15:00Z"
    },
    "returnedItemCount": 1,
    "truncated": false
  },
  "limitations": [
    "Some records could not be retrieved"
  ],
  "errors": [],
  "summary": "Relevant timeout events were found."
}
```

### 6.4 Error structure

Errors must be structured.

```json
{
  "code": "provider_timeout",
  "category": "external_dependency",
  "message": "The telemetry provider did not respond within the configured timeout.",
  "retryable": true,
  "sourceId": "uuid"
}
```

Error messages must not contain credentials or sensitive connection information.

---

## 7. Investigator Result Contract

Each logical investigator must produce a result conforming to a shared contract.

### 7.1 Required fields

- Task ID.
- Investigator type.
- Execution status.
- Start and completion timestamps.
- Evidence IDs.
- Retrieval metadata.
- Factual summary.
- Limitations.
- Structured errors.

### 7.2 Investigator types

Initial values:

- `log`
- `metrics`
- `trace`
- `deployment`
- `service_dependency`

The contract must permit future extension without changing the meaning of existing values.

### 7.3 Investigator status

- `completed`
- `partial`
- `failed`
- `skipped`
- `cancelled`

### 7.4 Rules

- Every evidence ID must resolve to a valid evidence record.
- A failed investigator may still reference evidence persisted before failure, if applicable.
- A skipped investigator must provide a reason.
- A partial investigator must identify the limitation.
- A completed investigator must not contain an unresolved execution failure.
- Investigator summaries must not claim more than the returned evidence supports.

---

## 8. Evidence Aggregation Contract

### 8.1 Purpose

The evidence aggregation stage combines investigator outputs into a coherent evidence set.

### 8.2 Contract

```json
{
  "investigationId": "uuid",
  "iteration": 1,
  "aggregatedAt": "2026-12-08T10:20:00Z",
  "evidenceIds": [
    "uuid",
    "uuid"
  ],
  "investigatorTaskIds": [
    "uuid",
    "uuid"
  ],
  "coverage": {
    "requestedCategories": [
      "log",
      "metric",
      "trace",
      "deployment"
    ],
    "availableCategories": [
      "log",
      "metric",
      "trace"
    ],
    "unavailableCategories": [
      "deployment"
    ],
    "limitations": [
      "Deployment integration is not configured"
    ]
  },
  "conflicts": [],
  "duplicatesRemoved": 2,
  "summary": "Logs, metrics, and traces were collected successfully."
}
```

### 8.3 Aggregation rules

- Deduplicate only when evidence equivalence can be established.
- Preserve the original evidence IDs or a documented canonical reference.
- Never merge observations from different sources without retaining provenance.
- Preserve contradictory observations.
- Track unavailable categories separately from empty categories.
- Aggregation must be deterministic where practical.
- Aggregation must not create unsupported causal conclusions.

---

## 9. Hypothesis Data Contract

### 9.1 Definition

A hypothesis is a proposed explanation for an incident based on available evidence.

It is not an established fact.

### 9.2 Hypothesis lifecycle

| Status | Meaning |
|---|---|
| candidate | Newly generated hypothesis |
| under_evaluation | Currently being evaluated |
| supported | Evidence supports the hypothesis |
| partially_supported | Some evidence supports it, but important uncertainty remains |
| contradicted | Evidence conflicts with the hypothesis |
| unverified | Insufficient evidence to assess it |
| rejected | Explicitly rejected through investigation or review |
| superseded | Superseded by a newer hypothesis version |

A hypothesis may be superseded by a newer hypothesis version. Previous versions must remain available for auditability.

### 9.3 Canonical hypothesis structure

```json
{
  "hypothesis_id": "hyp-001",
  "schema_version": "1.0",
  "investigation_id": "inv-001",
  "incident_id": "inc-001",
  "version": 1,
  "title": "Database connection pool exhaustion",
  "statement": "The payment service experienced elevated latency because its database connection pool became exhausted.",
  "proposed_mechanism": "Requests waited for available database connections, increasing response latency.",
  "affected_services": [
    {
      "service_id": "svc-payment",
      "service_name": "payment-service"
    }
  ],
  "supporting_evidence_ids": [
    "loki-9f3a2c1b"
  ],
  "contradicting_evidence_ids": [],
  "assumptions": [
    "The connection pool metrics accurately represent active connections."
  ],
  "missing_evidence_ids": [],
  "status": "candidate",
  "confidence": {
    "level": "medium",
    "basis": "Observed connection wait time increased during the incident window."
  },
  "created_at": "2026-12-08T10:25:00Z",
  "updated_at": "2026-12-08T10:25:00Z"
}
```

### 9.4 Hypothesis requirements

- Every hypothesis must have a clear statement.
- Supporting evidence IDs must reference existing evidence.
- Contradicting evidence IDs must reference existing evidence.
- The same evidence should not appear in both lists without an explicit documented reason.
- Assumptions must be explicit.
- Missing evidence must be represented separately.
- Hypothesis status must reflect the latest evaluation.
- Hypotheses must retain version history.

### 9.5 Confidence structure

Confidence is qualitative by default.

Allowed initial levels:

- `low`
- `medium`
- `high`
- `undetermined`

The `basis` field must explain the reason for the assessment.

Numeric confidence scores must not be introduced as calibrated probabilities unless a validated calibration method is established and documented.

---

## 10. Hypothesis Evaluation Contract

### 10.1 Purpose

The evaluation contract captures how a hypothesis was assessed against available evidence.

### 10.2 Evaluation outcomes

- `supported`
- `partially_supported`
- `contradicted`
- `unverified`
- `insufficient_evidence`

### 10.3 Contract

```json
{
  "evaluationId": "uuid",
  "investigationId": "uuid",
  "hypothesisId": "uuid",
  "hypothesisVersion": 1,
  "evaluatedAt": "2026-12-08T10:30:00Z",
  "outcome": "partially_supported",
  "supportingEvidenceIds": [
    "uuid"
  ],
  "contradictingEvidenceIds": [],
  "unresolvedQuestions": [
    "Were connection acquisition timeouts present throughout the incident?"
  ],
  "reasoningSummary": "Connection wait time increased, but direct evidence of pool exhaustion is incomplete.",
  "confidence": {
    "level": "medium",
    "basis": "The available metric evidence is consistent with the proposed mechanism."
  },
  "recommendedNextSteps": [
    "Retrieve connection pool utilization and acquisition timeout metrics."
  ]
}
```

### 10.4 Evaluation rules

- Evaluation must reference a specific hypothesis version.
- Evidence references must resolve.
- Contradicting evidence must remain visible.
- Evaluation must not silently change the original hypothesis statement.
- New evidence must result in a new evaluation record.
- A new evaluation must not overwrite previous evaluations.
- Evaluation reasoning must be traceable to the referenced evidence.

### 10.5 Multiple hypotheses

An investigation may contain multiple competing hypotheses.

The evaluator must not force a single winner when multiple explanations remain plausible.

---

## 11. Missing-Evidence Contract

### 11.1 Purpose

This contract records information gaps that prevent the investigation from reaching a stronger conclusion.

### 11.2 Gap categories

Initial categories:

- `missing_telemetry`
- `incomplete_telemetry`
- `provider_unavailable`
- `missing_service_context`
- `missing_deployment_data`
- `insufficient_time_coverage`
- `conflicting_observations`
- `unverified_assumption`
- `other`

### 11.3 Contract

```json
{
  "gap_id": "gap-001",
  "investigation_id": "inv-001",
  "category": "missing_telemetry",
  "description": "Connection acquisition timeout metrics are unavailable.",
  "related_hypothesis_ids": [],
  "required_evidence_type": "metric",
  "target_service_id": "svc-payment",
  "time_range": {
    "start": "2026-12-08T10:00:00Z",
    "end": "2026-12-08T10:15:00Z"
  },
  "impact": "high",
  "resolvable": true,
  "resolution_suggestion": "Configure or query database connection pool metrics.",
  "created_at": "2026-12-08T10:30:00Z"
}
```

### 11.4 Impact levels

- `low`
- `medium`
- `high`
- `critical`

Impact describes how significantly the missing information affects the investigation. It is not an incident severity rating.

### 11.5 Rules

- A missing-evidence item must describe a specific information gap.
- It may optionally reference one or more hypotheses (`related_hypothesis_ids` is optional on creation to avoid circular dependency with `Hypothesis.missing_evidence_ids`).
- It must not claim that an event did not occur.
- Provider unavailability must be distinguished from an empty successful query.
- The workflow may mark a gap as resolved when relevant evidence becomes available.
- Resolved gaps must remain available for investigation history.

---

## 12. RCA Report Contract

### 12.1 Definition

An RCA report is the structured output of an investigation.

It represents the best evidence-backed assessment available at a particular point in time.

### 12.2 Report review status & publication state

Separate human `review_status` (`pending_review`, `accepted`, `rejected`, `needs_more_investigation`) from `outcome` (`identified`, `probable`, `inconclusive`, `multiple_causes`) and `superseded` (`boolean`), so an `inconclusive` report can independently record `accepted` or `rejected`.

### 12.3 Root-cause outcome

The report must distinguish:

- `identified` — A defensible root cause is supported by available evidence.
- `probable` — Evidence suggests a likely root cause, but important uncertainty remains.
- `inconclusive` — Evidence is insufficient to establish a defensible root cause.
- `multiple_causes` — Multiple causes are supported and materially contribute to the incident.

### 12.4 Canonical RCA structure

```json
{
  "report_id": "rep-inv-001-v1",
  "schema_version": "1.0",
  "investigation_id": "inv-001",
  "incident_id": "inc-001",
  "version": 1,
  "review_status": "pending_review",
  "superseded": false,
  "outcome": "identified",
  "title": "Payment service latency caused by database connection pool exhaustion",
  "executive_summary": "The investigation identified database connection pool exhaustion as the primary cause of elevated payment service latency.",
  "scope": {
    "start": "2026-12-08T10:00:00Z",
    "end": "2026-12-08T10:15:00Z",
    "service_ids": [
      "svc-payment"
    ],
    "environments": [
      "production"
    ]
  },
  "incident_timeline": [
    {
      "timestamp": "2026-12-08T10:10:00Z",
      "description": "Timeout errors observed in payment service",
      "evidence_ids": ["loki-9f3a2c1b"]
    }
  ],
  "root_causes": [
    {
      "hypothesis_id": "hyp-001",
      "statement": "Database connection pool exhaustion increased request wait times.",
      "causal_explanation": "Requests waited for available connections, increasing response latency.",
      "confidence": {
        "level": "high",
        "basis": "Connection pool saturation and corresponding request latency were observed in the same incident window."
      },
      "supporting_evidence_ids": [
        "loki-9f3a2c1b"
      ],
      "contradicting_evidence_ids": []
    }
  ],
  "alternative_hypothesis_ids": [],
  "contributing_factors": [],
  "impact": {
    "summary": "Payment requests experienced elevated latency.",
    "evidence_ids": [
      "loki-9f3a2c1b"
    ],
    "limitations": []
  },
  "findings": [
    {
      "finding_id": "fnd-001",
      "statement": "Connection wait time increased during the incident.",
      "classification": "observed",
      "evidence_ids": [
        "loki-9f3a2c1b"
      ]
    }
  ],
  "missing_evidence_ids": [],
  "recommendations": [
    {
      "recommendation_id": "rec-001",
      "description": "Review database connection pool sizing and connection acquisition behavior.",
      "priority": "high",
      "related_hypothesis_ids": [
        "hyp-001"
      ],
      "type": "investigation_follow_up"
    }
  ],
  "limitations": [],
  "investigation_metadata": {
    "iteration_count": 2,
    "review_cycles_used": 0,
    "investigator_task_count": 6,
    "evidence_count": 12,
    "model_provider": "ollama",
    "model_identifier": "configured-model",
    "model_usage": [],
    "started_at": "2026-12-08T10:00:00Z",
    "completed_at": "2026-12-08T10:35:00Z"
  },
  "created_at": "2026-12-08T10:35:00Z"
}
```

The example is illustrative and does not establish a real incident finding.

### 12.5 RCA sections

#### Executive summary

A concise explanation of the incident and investigation result.

#### Scope

Must describe the time range, services, and environments covered by the investigation.

#### Root causes

Must reference evaluated hypotheses and evidence.

#### Alternative hypotheses

Must identify plausible alternatives that were not selected as the primary explanation.

#### Contributing factors

Must describe additional conditions that worsened or enabled the incident.

#### Findings

Must contain discrete claims with explicit classifications and evidence references.

#### Impact

Must include only impact supported by evidence. Unsupported estimates must be omitted or explicitly marked as estimates.

#### Recommendations

Must be clearly separated from findings.

Recommendations describe suggested human actions. They must not imply that SentinelAI executed those actions.

#### Limitations

Must describe incomplete telemetry, unavailable integrations, missing context, uncertainty, and other relevant restrictions.

### 12.6 Inconclusive report rules

An inconclusive report must:

- Use `status: inconclusive`.
- Use `outcome: inconclusive`.
- Describe what was investigated.
- Identify the evidence successfully retrieved.
- Identify missing or unavailable evidence.
- Preserve plausible hypotheses.
- Explain why no root cause could be established.
- Recommend additional evidence collection where useful.

An inconclusive report is a valid investigation output.

### 12.7 Report versioning

- Every report must have a stable report ID.
- Each generated version must increment the version number.
- Previous versions must remain accessible.
- Human review must reference a specific report version.
- A new investigation iteration must not overwrite an accepted report.
- Superseded reports must retain their historical contents.

---

## 13. Human Review Contract

### 13.1 Review outcomes

- `accepted`
- `rejected`
- `request_more_investigation`

### 13.2 Review contract

```json
{
  "review_id": "rev-001",
  "investigation_id": "inv-001",
  "report_id": "rep-inv-001-v1",
  "report_version": 1,
  "idempotency_key": "idem-rev-001",
  "decision": "needs_more_investigation",
  "comments": "Please verify whether the database connection pool was saturated throughout the incident.",
  "requested_evidence": [
    {
      "type": "metric",
      "description": "Database connection pool utilization",
      "service_id": "svc-payment"
    }
  ],
  "reviewer": {
    "reviewer_id": "usr-local-1",
    "display_name": "Engineer"
  },
  "reviewed_at": "2026-12-08T11:00:00Z"
}
```

### 13.3 Rules

- A review must reference an existing report and exact report version.
- A review decision must be explicit.
- Review comments must be preserved.
- Requested additional evidence must be structured where possible.
- A review must not modify the report it references.
- A subsequent investigation must generate a new report version.
- Duplicate review submissions must be prevented through idempotency.
- Reviewer identity must be validated by the backend.

The reviewer object is a display representation, not an authorization mechanism.

---

## 14. Investigation Summary Contract

### 14.1 Purpose

The investigation summary provides a compact representation for dashboards and investigation lists.

It must not contain the full evidence payload.

### 14.2 Contract

```json
{
  "investigation_id": "inv-001",
  "incident_id": "inc-001",
  "status": "waiting_for_review",
  "current_stage": "human_review",
  "iteration_count": 2,
  "evidence_count": 12,
  "hypothesis_count": 3,
  "report_id": "rep-inv-001-v1",
  "report_version": 1,
  "started_at": "2026-12-08T10:00:00Z",
  "updated_at": "2026-12-08T10:35:00Z",
  "completed_at": null,
  "config_fingerprint": "optional-64-char-sha256-hex-non-secret-config-fingerprint",
  "limitations": [
    "Deployment integration is unavailable"
  ]
}
```

This summary is a read-oriented representation. The authoritative `Investigation` lifecycle is owned by the **Python AI Engine** (`SPEC-004 §3.2`, `SPEC-005 v1.1 §7.2`), while the Go backend owns `Incident` and `InvestigationDispatch`.

---

## 15. Relationship and Referential Integrity

The following logical relationships must be preserved.

```mermaid
erDiagram
    INCIDENT ||--o{ INVESTIGATION : contains
    INVESTIGATION ||--o{ INVESTIGATION_TASK : executes
    INVESTIGATION_TASK ||--o{ EVIDENCE : produces
    INVESTIGATION ||--o{ EVIDENCE : collects
    EVIDENCE ||--o{ EVIDENCE : derives_from
    INVESTIGATION ||--o{ HYPOTHESIS : generates
    HYPOTHESIS ||--o{ HYPOTHESIS_EVALUATION : evaluated_by
    HYPOTHESIS }o--o{ EVIDENCE : references
    INVESTIGATION ||--o{ MISSING_EVIDENCE : identifies
    MISSING_EVIDENCE }o--o{ HYPOTHESIS : relates_to
    INVESTIGATION ||--o{ RCA_REPORT : produces
    RCA_REPORT }o--o{ HYPOTHESIS : references
    RCA_REPORT }o--o{ EVIDENCE : references
    RCA_REPORT ||--o{ HUMAN_REVIEW : reviewed_by
```

### 15.1 Integrity rules

1. Evidence must belong to a valid investigation.
2. Evidence must reference a valid originating task when produced by an investigator.
3. Derived evidence must reference its source evidence.
4. Hypotheses must reference evidence from the relevant investigation.
5. Evaluations must reference an existing hypothesis version.
6. Reports must reference existing hypotheses and evidence.
7. Reviews must reference an existing report version.
8. Deleted or unavailable source telemetry must not automatically delete the evidence metadata.
9. Historical evaluations and report versions must remain traceable.
10. Cross-investigation evidence references must be rejected unless an explicit shared-evidence mechanism is designed later.

---

## 16. Contract Validation Rules

### 16.1 Structural validation

All persisted and exchanged contracts must be validated against their corresponding schemas.

Validation must include:

- Required properties.
- Data types.
- UUID formats.
- Timestamp formats.
- Enum values.
- Maximum string lengths.
- Maximum array sizes.
- Nested object structure.
- Referential integrity where applicable.

### 16.2 Semantic validation

JSON Schema alone is insufficient for all business rules.

Additional application-level validation must enforce:

- Evidence belongs to the expected investigation.
- Hypothesis evidence references resolve.
- Report references resolve.
- Time ranges are valid.
- Derived evidence contains source references.
- Review decisions reference the correct report version.
- A report's outcome and status are compatible.
- Evidence classifications are consistent.
- Evaluation outcomes are consistent with the referenced hypothesis version.

### 16.3 Invalid contracts

When validation fails:

- Reject invalid data before persistence.
- Return structured validation errors.
- Identify the field or relationship that failed.
- Preserve relevant execution diagnostics.
- Do not silently discard invalid fields.
- Do not accept invalid LLM output as a valid domain object.

---

## 17. JSON Schema Organization

The implementation must maintain machine-readable JSON Schema files alongside this specification.

Recommended structure:

```text
contracts/
├── schemas/
│   ├── common/
│   │   ├── identifier.schema.json
│   │   ├── timestamp.schema.json
│   │   ├── time-range.schema.json
│   │   ├── attributes.schema.json
│   │   ├── error.schema.json
│   │   └── confidence.schema.json
│   │
│   ├── evidence/
│   │   ├── evidence.schema.json
│   │   ├── evidence-source.schema.json
│   │   ├── evidence-payload-reference.schema.json
│   │   ├── evidence-retrieval-result.schema.json
│   │   └── evidence-aggregation.schema.json
│   │
│   ├── investigation/
│   │   ├── investigation-plan.schema.json
│   │   ├── investigation-iteration.schema.json
│   │   ├── investigator-result.schema.json
│   │   ├── investigation-summary.schema.json
│   │   ├── model-usage.schema.json
│   │   └── missing-evidence.schema.json
│   │
│   ├── hypothesis/
│   │   ├── hypothesis.schema.json
│   │   └── hypothesis-evaluation.schema.json
│   │
│   ├── rca/
│   │   ├── rca-report.schema.json
│   │   ├── timeline-event.schema.json
│   │   ├── rca-finding.schema.json
│   │   └── rca-recommendation.schema.json
│   │
│   ├── review/
│   │   └── human-review.schema.json
│   │
│   ├── audit/
│   │   └── audit-event.schema.json
│   │
│   └── evaluation/
│       ├── synthetic-scenario.schema.json
│       └── evaluation-result.schema.json
│
└── examples/
    ├── evidence/
    ├── hypotheses/
    ├── evaluations/
    ├── reports/
    └── reviews/
```

### 17.1 Schema standard

Use JSON Schema Draft 2020-12.

Each schema must:

- Declare its JSON Schema dialect (`https://json-schema.org/draft/2020-12/schema`).
- Have a stable `$id` (e.g., `https://sentinelai.local/schemas/v1/<domain>/<name>.schema.json`).
- Define required properties and explicit `["<type>", "null"]` types where `null` is permitted.
- Define supported enums.
- Set explicit bounds for arrays and strings where appropriate (including bounded `attributes.schema.json` with `maxProperties` and key/value `maxLength`).
- Reject unexpected properties by default (`additionalProperties: false`) for stable persisted contracts.
- Use `$ref` for shared definitions.
- Include descriptions for non-obvious fields.

Where extensibility is required, use an explicitly defined extension object rather than permitting arbitrary top-level properties.

### 17.2 Example files

Each major contract must have at least one valid example.

Examples must be validated against the corresponding JSON Schema in automated tests.

Examples must use synthetic data and must not contain production credentials or sensitive telemetry.

### 17.3 Contract source of truth

The JSON Schema files are the machine-readable validation authority.

This document defines their semantics and business rules.

If the document and schemas conflict, implementation must stop and report the inconsistency. The team must resolve it explicitly rather than silently selecting one representation.

---

## 18. Go and Python Contract Compatibility

### 18.1 Go backend

Go must use strongly typed structures for contracts it owns or consumes.

Requirements:

- Avoid untyped `map[string]interface{}` as the primary domain representation.
- Validate incoming JSON.
- Preserve unknown provider-specific information only in explicitly extensible metadata fields.
- Validate references before persistence.
- Keep API DTOs separate from database models where appropriate.

### 18.2 Python AI Engine

Python must use typed models for contract validation.

Recommended implementation direction:

- Pydantic models for runtime validation.
- JSON Schema as the shared contract definition.
- Explicit conversion between model objects and persistence representations.
- No direct persistence of arbitrary raw LLM output.

### 18.3 Cross-language compatibility

The same logical payload must validate in both Go and Python.

The implementation must test:

- UUID parsing.
- UTC timestamp parsing.
- Optional and nullable properties.
- Enum compatibility.
- Numeric boundaries.
- Nested object validation.
- Unknown property handling.
- Maximum payload limits.

### 18.4 Avoiding schema drift

- JSON Schema must be version-controlled.
- Changes must be reviewed.
- Go and Python tests must validate shared fixtures.
- Contract changes must be reflected in SPEC-007.
- Generated types may be used, but generated code must not replace the authoritative schemas.

---

## 19. Contract Versioning and Evolution

### 19.1 Versioning strategy

Use semantic versioning for contract schema versions.

Examples:

- `1.0` — Initial stable contract.
- `1.1` — Backward-compatible optional field addition.
- `2.0` — Breaking structural or semantic change.

The `schemaVersion` field must identify the contract version.

### 19.2 Backward-compatible changes

Generally compatible changes include:

- Adding optional fields.
- Adding new explicitly supported metadata.
- Adding new optional descriptive information.

These changes still require review and compatibility testing.

### 19.3 Breaking changes

Examples:

- Removing a required property.
- Changing a property type.
- Changing the meaning of an existing enum.
- Renaming a field.
- Changing identity semantics.
- Changing evidence classification semantics.

Breaking changes require:

1. Updated specification.
2. Schema version increment.
3. Migration strategy.
4. Compatibility testing.
5. Explicit implementation approval.

### 19.4 Historical data

Persisted historical evidence, hypotheses, evaluations, and reports must retain their original schema version.

The application must not silently reinterpret historical records using a newer schema.

---

## 20. Data Integrity, Privacy and Retention

### 20.1 Integrity

- Evidence IDs must be stable.
- Payload hashes should be used where integrity verification is needed.
- Evidence provenance must not be overwritten.
- Historical report versions must be immutable.
- Review decisions must be auditable.

### 20.2 Sensitive information

Telemetry may contain:

- Personal identifiers.
- Authentication tokens.
- Session identifiers.
- Internal hostnames.
- Request payloads.
- Other confidential operational information.

The implementation must:

- Avoid storing unnecessary sensitive fields.
- Apply redaction before sending evidence to an LLM.
- Prevent secrets from entering summaries and RCA reports.
- Avoid logging raw sensitive evidence.
- Support configurable retention and deletion policies.
- Preserve enough provenance to understand the origin of redacted evidence.

### 20.3 Retention

Retention policies must be configurable for:

- Evidence metadata.
- Raw evidence payloads.
- Hypotheses.
- Evaluations.
- RCA reports.
- Human reviews.
- Investigation execution metadata.

Deleting raw payloads must not automatically erase the historical fact that an evidence item was collected.

Retention and deletion implementation details will be refined in SPEC-015 and SPEC-016.

---

## 21. Testing Requirements

### 21.1 Schema tests

- Every schema is valid Draft 2020-12 JSON Schema.
- Every example validates.
- Invalid examples are rejected.
- Required fields are enforced.
- Enum values are enforced.
- Timestamp and UUID formats are validated.
- Array and string limits are enforced.

### 21.2 Referential integrity tests

- Hypothesis references valid evidence.
- Evaluation references valid hypothesis versions.
- RCA references valid hypotheses and evidence.
- Review references valid report versions.
- Derived evidence references source evidence.
- Cross-investigation references are rejected.

### 21.3 Semantic tests

- Empty successful retrieval is distinct from failed retrieval.
- Partial retrieval is represented correctly.
- Provider unavailability is not interpreted as absence of evidence.
- Inconclusive reports do not claim established root causes.
- Contradictory evidence remains visible.
- Recommendations are not presented as completed actions.
- Historical report versions remain unchanged.

### 21.4 Cross-language contract tests

The same example fixtures must be validated by Go and Python.

Any incompatibility must fail CI.

### 21.5 LLM output tests

Test invalid or misleading model outputs, including:

- Missing required evidence references.
- Non-existent evidence IDs.
- Invalid enum values.
- Malformed timestamps.
- Unsupported confidence values.
- Oversized content.
- Unexpected fields.
- Unsupported causal statements.

Invalid model output must never be persisted as a valid domain contract.

---

## 22. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| DC-AC-001 | Every canonical contract has a documented schema | Schema inventory |
| DC-AC-002 | Evidence records preserve source provenance | Schema and integration test |
| DC-AC-003 | Evidence distinguishes observed and derived data | Validation test |
| DC-AC-004 | Retrieval distinguishes success, partial, empty, and failure | Unit test |
| DC-AC-005 | Provider unavailability is not represented as empty evidence | Semantic test |
| DC-AC-006 | Investigator results follow a shared contract | Contract test |
| DC-AC-007 | Evidence aggregation preserves provenance and conflicts | Integration test |
| DC-AC-008 | Hypotheses reference valid supporting and contradicting evidence | Referential integrity test |
| DC-AC-009 | Hypothesis evaluations reference specific versions | Persistence test |
| DC-AC-010 | Missing-evidence records describe explicit information gaps | Schema and semantic test |
| DC-AC-011 | RCA reports reference valid evidence and hypotheses | Referential integrity test |
| DC-AC-012 | Inconclusive RCA reports are supported | Contract test |
| DC-AC-013 | RCA reports preserve version history | Persistence test |
| DC-AC-014 | Human reviews reference exact report versions | Validation test |
| DC-AC-015 | Invalid LLM-generated payloads are rejected | Unit test |
| DC-AC-016 | JSON Schemas use Draft 2020-12 | Schema validation |
| DC-AC-017 | Go and Python validate shared `contracts/examples/` fixtures consistently in CI | Cross-language CI test |
| DC-AC-018 | Contract examples validate against their Draft 2020-12 schemas | Automated schema test |
| DC-AC-019 | Sensitive information (`Bearer`, `api_key`, emails) is redacted with `redacted=true` | Security test |
| DC-AC-020 | Contract schema versions are retained with historical records | Persistence test |
| DC-AC-021 | Contract payloads enforce configured size limits (`snippet <= 2000` chars, bounded arrays) | Validation test |
| DC-AC-022 | Reports distinguish findings, hypotheses, and recommendations | RCA semantic test |

---

## 23. Requirement Traceability

Every contract requirement must be traceable to:

- The parent requirement in SPEC-002.
- The relevant use case in SPEC-003.
- The domain model in SPEC-004.
- The investigation workflow in SPEC-006.
- The JSON Schema file.
- The Go or Python implementation component.
- The verification test.

The traceability matrix must identify which component owns each contract and which component consumes it.

No contract should be implemented independently in Go and Python with different semantics.

---

## 24. Dependencies on Subsequent Specifications

| Specification | Dependency |
|---|---|
| SPEC-008: Public and Internal API Contracts | Defines how these contracts are exchanged over HTTP and SSE |
| SPEC-013: Observability Integration Design | Defines provider-specific source metadata and retrieval normalization |
| SPEC-014: Frontend UX and Design Specification | Defines how evidence, hypotheses, and reports are presented |
| SPEC-015: Infrastructure and Podman Specification | Defines persistence and runtime configuration |
| SPEC-016: Security and Threat Model | Defines redaction, access controls, sensitive data handling, and retention requirements |
| SPEC-017: Testing and AI Evaluation | Defines quality metrics and investigation evaluation thresholds |
| SPEC-019: Operations and Installation | Defines contract-related operational metrics and tracing |

---

## 25. Open Design Decisions

| ID | Decision | Recommended initial direction |
|---|---|---|
| DC-OD-001 | JSON Schema ownership | Version-controlled shared contracts directory |
| DC-OD-002 | Runtime Python validation | Pydantic |
| DC-OD-003 | Runtime Go validation | Strongly typed structs plus schema/semantic validation |
| DC-OD-004 | Evidence payload storage | PostgreSQL-backed storage initially, with bounded payloads |
| DC-OD-005 | Evidence deduplication | Content hash plus source and time-window context; never deduplicate solely by text similarity |
| DC-OD-006 | Historical schema handling | Preserve original schema version and validate during reads |
| DC-OD-007 | Confidence representation | Qualitative confidence with an explanatory basis |
| DC-OD-008 | Contract generation | Consider generated Go/Python types only after schemas stabilize |

These decisions should be reviewed before implementation. Any material change must be recorded through an ADR.

---

## 26. Change History

| Version | Date | Changes |
|---|---|---|
| 1.0 | 2026-12-08 | Initial evidence, hypothesis, evaluation, RCA, and review contracts |
| 1.1 | 2026-12-08 | Applied SPEC-007 review fixes (`CRIT-01`–`CRIT-03`, `MAJ-01`–`MAJ-06`, `MIN-01`–`MIN-05`): standardized on `snake_case` + prefixed/UUID identifiers, fixed `Investigation` ownership in `§14.2`, added bounded `snippet`/`redacted`/`status`/`timestamp_available` to `Evidence`, separated `RCAReport.review_status` from `outcome`/`superseded`, added `incident_timeline` + `idempotency_key` + missing schemas in `§17`, and aligned `§20.3`/`§24` with `SPEC-008`–`SPEC-020`. |

---

**End of SPEC-007**