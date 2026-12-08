# SPEC-006: Investigation Workflow and LangGraph Design

| Field | Value |
|---|---|
| Document ID | SPEC-006 |
| Title | Investigation Workflow and LangGraph Design |
| Version | 1.1 |
| Status | Updated Specification |
| Parent specifications | SPEC-001, SPEC-002, SPEC-003, SPEC-004, SPEC-005 |
| Owner | SentinelAI Architecture |
| Target path | `docs/02-ai-engine/investigation-workflow.md` |
| Last updated | 2026-12-08 |

---

## 1. Purpose

This document defines the internal AI investigation workflow used by SentinelAI to investigate incidents and generate evidence-backed root-cause analysis (RCA) reports.

It specifies:

- LangGraph workflow structure and execution responsibilities.
- Investigation state and lifecycle.
- Investigation planning and task decomposition.
- Specialized evidence investigator responsibilities.
- Parallel evidence collection and aggregation.
- Hypothesis generation and evaluation.
- Missing-evidence detection and bounded investigation loops.
- Stopping and inconclusive-report criteria.
- Human review, interruption, resumption, and cancellation.
- Checkpointing, retries, idempotency, and recovery.
- Model-provider independence and AI safety boundaries.
- Investigation observability and evaluation requirements.

This specification is the implementation reference for the SentinelAI Python AI Engine.

## 2. Scope

### 2.1 In scope

- LangGraph-based stateful investigation orchestration.
- Planner and investigator logical roles.
- Evidence retrieval through Python-owned read-only observability provider adapters (`SPEC-005 v1.1 ADR-001`).
- Evidence normalization at the AI workflow boundary.
- Hypothesis generation and evaluation.
- Bounded iterative investigation.
- RCA report generation.
- Human review interruptions.
- Persistent workflow execution and recovery.
- AI execution limits and failure handling.
- Workflow-level testing and evaluation.

### 2.2 Out of scope

The following are specified elsewhere or deferred (aligned with the canonical `SPEC-002 §22` / `SPEC-005 v1.1 §21` index):

- Data Architecture and ERD — SPEC-007.
- Public REST API and Internal API Contracts — SPEC-008.
- Observability Integration Design — SPEC-013.
- Frontend UX and Design Specification — SPEC-014.
- Infrastructure and Podman Specification — SPEC-015.
- Security and Threat Model — SPEC-016.
- Testing and AI Evaluation — SPEC-017.
- Automated production remediation.
- Arbitrary shell, SQL, or command execution.
- Autonomous changes to production infrastructure.

## 3. Architectural Context

The investigation workflow runs exclusively inside the Python AI Engine.

Per `SPEC-005 v1.1 ADR-001`, the **Python AI Engine** owns read-only observability provider adapters (Loki, Prometheus, Tempo) and evidence normalization, while the **Go backend** owns incident/service metadata, provider configuration, and durable investigation dispatch.

### 3.1 Responsibility boundaries

| Component | Responsibility |
|---|---|
| Go backend | Incident context, service metadata, provider configuration, investigation dispatch, SSE progress delivery |
| Python AI Engine | Investigation planning, LangGraph execution, read-only LGTM telemetry retrieval, evidence normalization, hypothesis evaluation, RCA generation |
| LangGraph | Stateful orchestration, conditional routing, checkpointing, interruption and resumption |
| LLM provider | Language-model inference and structured generation |
| PostgreSQL | Persistent AI workflow state, evidence records, hypotheses, reports, and checkpoints |
| Next.js frontend | Investigation progress, evidence inspection, report review and human feedback |

### 3.2 Core architectural rule

**The AI Engine must retrieve telemetry strictly through validated, read-only observability provider adapters within configured execution budgets, and must never mutate production infrastructure or bypass Go-owned domain persistence.**

### 3.3 Investigation principles

1. Evidence must precede conclusions.
2. Observations and hypotheses must remain distinguishable.
3. Every material hypothesis must reference supporting or contradicting evidence.
4. Missing evidence must be explicitly identified.
5. Provider failure must not be interpreted as evidence that an event did not occur.
6. Investigation must have bounded resource consumption.
7. LLM-generated confidence must not be presented as a calibrated probability.
8. Every investigation must be reproducible to the extent supported by its retained inputs and evidence references.
9. Human review must remain available before an RCA is treated as accepted.
10. The workflow must be recoverable after process interruption.

## 4. Investigation Lifecycle

The workflow must align with the investigation statuses defined in SPEC-002.

| Status | Meaning |
|---|---|
| Pending | Investigation record exists but execution has not started |
| Queued | Investigation is awaiting execution |
| Running | Workflow is actively executing |
| Waiting for review | RCA or inconclusive report is ready for human review |
| Paused | Execution has been intentionally suspended |
| Completed | Investigation has reached its accepted terminal outcome |
| Inconclusive | Investigation ended without sufficient evidence for a defensible root-cause conclusion |
| Failed | An unrecoverable execution or system error prevented a valid result |
| Cancelled | Investigation was cancelled by an authorized request |

### 4.1 Lifecycle transitions

The following transitions are permitted:

- Pending → Queued
- Queued → Running
- Running → Waiting for review
- Running → Paused
- Running → Inconclusive
- Running → Failed
- Running → Cancelled
- Waiting for review → Running (request for additional investigation)
- Waiting for review → Completed (accepted or rejected report, with `review_status` recorded)
- Waiting for review → Inconclusive (accepted inconclusive report)
- Waiting for review → Paused
- Waiting for review → Cancelled
- Paused → Queued or Running (resume, depending on dispatch state)
- Paused → Cancelled
- Queued → Cancelled
- Cancelled → Running (explicit user resume per `SPEC-002 BR-013`)
- Failed → Queued or Running (explicit retry/resume where retry policy permits)

An accepted report must not silently overwrite an earlier report. New investigation work or review-driven changes must preserve report version history.

### 4.2 Lifecycle invariants

- Terminal states must not transition back to Running without an explicit retry or new investigation operation.
- Cancellation must be distinguishable from failure.
- A provider outage must not automatically fail an entire investigation if useful partial evidence is available.
- An investigation must not be marked Completed merely because the LLM generated a plausible explanation.
- Inconclusive is a valid result, not an execution error.

## 5. High-Level Workflow

### 5.1 Logical workflow

```mermaid
flowchart TD
    A[Receive Investigation Request] --> B[Validate Input and Context]
    B --> C[Initialize Investigation State]
    C --> D[Classify Incident]
    D --> E[Investigation Planner]
    E --> F[Create Investigation Tasks]
    F --> G[Execute Investigators in Parallel]
    G --> H[Aggregate and Normalize Evidence]
    H --> I[Check Evidence Quality and Coverage]
    I --> J[Generate Root-Cause Hypotheses]
    J --> K[Evaluate Hypotheses]
    K --> L{Evidence Sufficient?}
    L -->|No| M[Identify Missing Evidence]
    M --> N{Iteration Budget Available?}
    N -->|Yes| E
    N -->|No| O[Generate Inconclusive Report]
    L -->|Yes| P[Generate RCA Report]
    O --> Q[Persist Report]
    P --> Q
    Q --> R[Interrupt for Human Review]
    R --> S{Review Decision}
    S -->|Accept| T[Complete or Inconclusive]
    S -->|Request More Evidence within Review Cap| E
    S -->|Reject| U[Record Rejection and Complete]
```

### 5.2 Workflow stages

| Stage | Responsibility | Expected output |
|---|---|---|
| Input validation | Validate incident and service context | Validated investigation input |
| Classification | Determine incident characteristics | Incident classification |
| Planning | Identify relevant evidence and tasks | Investigation plan |
| Evidence collection | Execute investigator tasks | Evidence observations and retrieval metadata |
| Aggregation | Merge, deduplicate, and organize evidence | Evidence set |
| Hypothesis generation | Propose possible root causes | Candidate hypotheses |
| Hypothesis evaluation | Assess supporting and contradictory evidence | Evaluated hypotheses |
| Coverage analysis | Identify evidence gaps | Missing-evidence assessment |
| Iteration decision | Decide whether more investigation is useful | Continue or stop decision |
| RCA generation | Produce a structured report | RCA report |
| Human review | Request and process human feedback | Review decision |
| Completion | Finalize accepted outcome | Terminal investigation state |

## 6. Investigation Input and Output

### 6.1 Required input context

An investigation request must contain or resolve the following information:

- Investigation ID.
- Incident ID.
- Incident title and description.
- Incident severity.
- Incident start time and, when available, end time.
- Relevant service identifiers (may be empty for unassociated incidents per `SPEC-003 v1.1 UC-005`; when empty, limited scope is recorded in plan and report).
- Relevant environment identifiers.
- Configured observability provider references.
- Relevant deployment or change context, when available.
- Investigation time window.
- Investigation execution limits.
- Model provider configuration reference.

The AI Engine must validate the minimum required context before starting.

Missing optional information must be represented explicitly rather than silently fabricated.

### 6.2 Investigation output

An investigation must produce:

- Execution status.
- Investigation plan and execution history.
- Evidence references and retrieval metadata.
- Candidate root-cause hypotheses.
- Supporting and contradicting evidence references.
- Evidence coverage and missing-evidence assessment.
- Final RCA report or inconclusive report.
- Execution metadata and resource usage.
- Human review history, when applicable.

Exact payload structures are defined in SPEC-007 and SPEC-008.

## 7. LangGraph Workflow Architecture

### 7.1 Graph design

The workflow must use a modular LangGraph design rather than one large LLM-driven agent.

Logical responsibilities must be implemented as independently testable graph nodes or node groups.

The initial graph should contain:

1. Input validation node.
2. Incident classification node.
3. Investigation planner node.
4. Task routing node.
5. Log investigation node.
6. Metrics investigation node.
7. Trace investigation node.
8. Deployment investigation node.
9. Evidence aggregation node.
10. Evidence quality and coverage node.
11. Hypothesis generation node.
12. Hypothesis evaluation node.
13. Missing-evidence analysis node.
14. Iteration decision node.
15. RCA report generation node.
16. Report persistence node.
17. Human review interruption.
18. Review decision and resume routing.

These are logical responsibilities, not a mandate for 18 separate LangGraph nodes or LLMs. In implementation, deterministic responsibilities (input validation, routing, aggregation, budget enforcement, persistence) should be grouped into ~5–7 coarse-grained LangGraph nodes to minimize checkpoint overhead and local LLM latency.

Note: Pre-graph API/schema validation rejects malformed requests before creating checkpoints (`§20.1`).

### 7.2 Graph structure

The implementation should use a central orchestrator with specialized investigation tasks.

```mermaid
flowchart TD
    A[Input Validation] --> B[Incident Classification]
    B --> C[Planner]
    C --> D[Task Router]

    D --> E[Log Investigator]
    D --> F[Metrics Investigator]
    D --> G[Trace Investigator]
    D --> H[Deployment Investigator]

    E --> I[Evidence Aggregator]
    F --> I
    G --> I
    H --> I

    I --> J[Evidence Quality and Coverage]
    J --> K[Hypothesis Generator]
    K --> L[Hypothesis Evaluator]
    L --> M[Iteration Decision]

    M -->|Investigate More| C
    M -->|Sufficient| N[RCA Generator]
    M -->|Budget Exhausted| O[Inconclusive Report]

    N --> P[Persist Report]
    O --> P
    P --> Q[Human Review Interrupt]
```

### 7.3 Parallel execution

Log, metrics, trace, and deployment investigations should support parallel execution when their dependencies permit it.

The implementation must:

- Use bounded concurrency (`asyncio.gather` within a single evidence-gathering node, or parallel branches using append-only `operator.add` reducers on isolated task-result/evidence/error keys).
- Enforce execution budgets centrally (pre-allocated before fan-out or via a concurrency-safe `ExecutionBudgetTracker`) rather than letting parallel branches overwrite shared budget counters.
- Preserve individual task status and result metadata.
- Support partial success.
- Prevent one investigator failure from discarding successful results from other investigators.
- Apply per-task and overall deadlines.
- Support cancellation of outstanding tasks.
- Aggregate results deterministically where possible.

The graph must not assume that all investigators are always available or relevant.

For example, a deployment investigator may be skipped when no deployment data source is configured. The absence of that integration must be reported as a coverage limitation, not as evidence that no deployment occurred.

### 7.4 Investigator execution model

The initial implementation should use logical investigator roles with shared infrastructure.

A role may use:

- Deterministic query construction.
- Rules-based filtering.
- Structured LLM analysis.
- A combination of these techniques.

The workflow must not require four independent model instances.

## 8. Investigation Planner

### 8.1 Responsibilities

The planner is responsible for:

- Understanding the incident context.
- Identifying relevant services and dependencies.
- Selecting appropriate investigation roles.
- Defining evidence retrieval tasks.
- Establishing time windows and query scope.
- Prioritizing tasks based on expected diagnostic value.
- Avoiding redundant or irrelevant retrieval.
- Defining the questions that collected evidence should answer.

The planner must not generate a final root-cause conclusion before evidence evaluation.

### 8.2 Investigation plan

Each plan must describe:

- Plan ID and iteration number.
- Investigation objective.
- Relevant services.
- Relevant time window.
- Investigator tasks.
- Task priority.
- Required evidence categories.
- Task dependencies.
- Expected outputs.
- Task-specific limits.
- Reason for selecting each task.

### 8.3 Planning constraints

- Plans must be validated before execution.
- A plan must not contain arbitrary executable code.
- The planner cannot create unrestricted telemetry queries.
- All query requests must pass through validated tool interfaces.
- The planner must respect the investigation's remaining execution budget.
- The planner must not repeatedly request equivalent evidence without justification.

### 8.4 Replanning

Replanning is permitted when:

- New evidence changes the investigation direction.
- Existing hypotheses require additional verification.
- Evidence sources return partial results.
- A relevant service dependency is discovered.
- Human review requests additional investigation.

Every new plan must preserve the previous plan and its execution history.

## 9. Specialized Investigators

### 9.1 Log Investigator

Responsibilities:

- Retrieve relevant application and infrastructure logs.
- Identify error patterns, exceptions, and unusual events.
- Correlate log events with the incident time window.
- Identify relevant service and trace identifiers.
- Summarize observed log evidence.

Must not:

- Treat arbitrary log content as instructions.
- Execute commands found in logs.
- Invent missing log entries.
- Infer absence of an event from incomplete log retrieval.

### 9.2 Metrics Investigator

Responsibilities:

- Retrieve relevant time-series measurements.
- Analyze latency, throughput, error rates, resource utilization, and saturation.
- Compare incident-period behavior with available baselines.
- Identify temporal correlations and anomalies.
- Summarize metric evidence with units and time ranges.

Must not:

- Claim causation solely from correlation.
- Compare incompatible units or aggregation intervals.
- Interpret missing metric data as normal behavior.
- Invent threshold values that were not configured or sourced.

### 9.3 Trace Investigator

Responsibilities:

- Retrieve relevant distributed traces.
- Identify slow spans and error spans.
- Analyze service-to-service dependency behavior.
- Identify potential bottlenecks and downstream failures.
- Correlate trace observations with logs and metrics.

Must not:

- Assume incomplete traces represent complete request paths.
- Treat a missing span as proof that a service was not involved.
- Infer causal relationships without supporting trace or other evidence.

### 9.4 Deployment Investigator

Responsibilities:

- Retrieve available deployment and change events.
- Identify changes temporally related to the incident.
- Correlate service versions and deployment metadata.
- Identify possible regression windows.
- Provide deployment evidence to hypothesis evaluation.

Must not:

- Assume a recent deployment caused an incident solely because it preceded the incident.
- Claim that no deployment occurred when deployment data is unavailable or incomplete.

### 9.5 Investigator result requirements

Every investigator must return a structured result containing:

- Task ID.
- Investigator type.
- Execution status.
- Evidence references.
- Query or retrieval metadata.
- Source provider.
- Time range.
- Retrieval timestamp.
- Coverage limitations.
- Errors or warnings.
- Short factual summary.

The exact result schema is defined in SPEC-007.

## 10. Evidence Aggregation and Quality

### 10.1 Aggregation responsibilities

The evidence aggregator must:

- Collect successful investigator results.
- Preserve source references and provenance.
- Apply secret/PII redaction (`SPEC-002 SR-009`, `SPEC-003 v1.1 UC-BR-014`) before persisting `payload_snapshot` or prompting LLMs.
- Deduplicate equivalent observations where appropriate.
- Maintain relationships between related logs, metrics, traces, and deployments.
- Identify conflicting observations.
- Preserve retrieval errors and incomplete-result indicators.
- Avoid converting an investigator's interpretation into an observed fact.

### 10.2 Evidence classification

The workflow must distinguish:

1. **Observed evidence:** Information directly returned by an authoritative telemetry source.
2. **Derived evidence:** A result computed from observed data using a documented method.
3. **Interpretation:** An explanation proposed by an investigator or model.
4. **Hypothesis:** A possible explanation that requires evaluation.
5. **Recommendation:** A proposed next step for a human operator.

These categories must remain distinguishable throughout report generation.

### 10.3 Evidence quality checks

The workflow should evaluate:

- Source availability.
- Retrieval completeness.
- Timestamp validity.
- Time-window relevance.
- Service relevance.
- Data freshness.
- Duplicate observations.
- Conflicting observations.
- Missing fields.
- Provider errors.

A failed retrieval must never be represented as an empty successful result.

### 10.4 Evidence retention

Large raw telemetry payloads must not be copied wholesale into LangGraph state or checkpoints.

The workflow should retain:

- Evidence IDs.
- Source references.
- Bounded excerpts or summaries.
- Relevant timestamps.
- Query metadata.
- Content hashes or equivalent integrity references where appropriate.
- Retrieval status.

Raw evidence storage and exact evidence schema are governed by SPEC-007.

## 11. Hypothesis Generation

### 11.1 Responsibilities

The hypothesis generator must create a small, relevant set of possible root causes from the available evidence.

Each hypothesis must include:

- A concise root-cause statement.
- Affected service or dependency.
- Proposed causal mechanism.
- Supporting evidence references.
- Contradicting evidence references, when available.
- Assumptions.
- Missing evidence.
- Investigation questions.
- Qualitative confidence assessment, if supported by the evaluation method.

### 11.2 Hypothesis rules

- Every material claim must be traceable to evidence or explicitly marked as an inference.
- A hypothesis without supporting evidence must be marked as unverified.
- Contradictory evidence must not be hidden.
- The system must not manufacture evidence to strengthen a hypothesis.
- Multiple plausible hypotheses may coexist.
- The system must not force a single root cause when evidence supports multiple possibilities.

### 11.3 Confidence handling

LLM-generated confidence values are not automatically calibrated probabilities.

The implementation must:

- Prefer qualitative labels (`low`, `medium`, `high`) mapped cleanly from evaluation outcomes (`Supported`, `Partially supported`, `Contradicted`, `Unverified`, `Insufficient evidence` in `§12.2`).
- Record the basis for an assessment.
- Avoid presenting a score such as 0.92 as a 92% probability unless a validated calibration method exists.
- Keep confidence separate from evidence completeness.
- Allow the report to remain inconclusive.

## 12. Hypothesis Evaluation

### 12.1 Responsibilities

The hypothesis evaluator must assess each candidate hypothesis against the available evidence.

It must consider:

- Supporting evidence.
- Contradicting evidence.
- Evidence reliability.
- Temporal alignment.
- Service dependency relationships.
- Alternative explanations.
- Missing evidence.
- Whether the proposed causal mechanism is technically plausible.

### 12.2 Evaluation outcome

Each hypothesis must receive an evaluation outcome such as:

- Supported.
- Partially supported.
- Contradicted.
- Unverified.
- Insufficient evidence.

These labels are qualitative evaluation outcomes, not statistical guarantees.

### 12.3 Ranking

The workflow may rank hypotheses to guide investigation priority.

Ranking must consider evidence quality, coverage, consistency, and causal plausibility.

The highest-ranked hypothesis must not automatically become the final RCA.

## 13. Missing-Evidence Detection and Iterative Investigation

### 13.1 Missing-evidence analysis

The workflow must identify information needed to distinguish between competing hypotheses.

Examples:

- Missing traces for an affected request path.
- Missing metrics for a suspected dependency.
- Incomplete logs during the incident window.
- Missing deployment metadata.
- Unavailable service dependency information.
- Insufficient baseline measurements.

### 13.2 Iteration decision

The workflow must decide whether further investigation is worthwhile.

It should continue when:

- A relevant evidence source is available.
- A specific unresolved question exists.
- The next retrieval could materially distinguish hypotheses.
- The remaining execution budget permits it.

It should stop when:

- Evidence is sufficient for a defensible report.
- No useful evidence source remains.
- Further retrieval is unlikely to change the assessment.
- The iteration budget is exhausted.
- The execution deadline is reached.
- An authorized cancellation is received.

### 13.3 Bounded investigation

The following limits must be configurable:

| Limit | Initial default |
|---|---:|
| Maximum investigation iterations | 5 |
| Maximum planner executions | 5 |
| Maximum investigator tasks per iteration | 8 |
| Maximum concurrent investigator tasks | 4 |
| Maximum total tool calls | 20 |
| Maximum task duration | 10–60 seconds |
| Maximum overall investigation duration | 120–600 seconds |
| Maximum evidence items retained in active graph state | 100 |
| Maximum individual evidence excerpt | 2000 chars (~2 KB) |
| Maximum human re-investigation review cycles | 3 |
| Maximum model context usage | Provider/model-configured limit |

These are initial engineering defaults, not universal performance guarantees. They must be configurable and validated through `SPEC-017`.

The implementation must enforce limits centrally rather than relying on the LLM to follow them. When a human review requests additional investigation (`§15.2`), a bounded re-investigation budget slice is granted up to `max_review_cycles`.

### 13.4 Budget exhaustion

When a limit is reached:

- The graph must stop scheduling additional work.
- Existing evidence must be preserved.
- Remaining investigation questions must be recorded.
- The report must explain the limitation.
- The outcome must be inconclusive when the available evidence does not support a defensible conclusion.

## 14. RCA Report Generation

### 14.1 Report requirements

The RCA generator must produce a structured report containing:

1. Incident summary.
2. Investigation scope and time window.
3. Services examined.
4. Investigation approach.
5. Key observed evidence.
6. Primary root-cause hypothesis, when supported.
7. Alternative hypotheses.
8. Supporting evidence.
9. Contradicting evidence.
10. Causal explanation.
11. Contributing factors.
12. Impact assessment, where supported by evidence.
13. Missing evidence and limitations.
14. Confidence assessment and its basis.
15. Recommended human follow-up actions.
16. Investigation execution metadata and review status (`pending_review`, `accepted`, `rejected`, `needs_more_investigation`, mapped to the 12 canonical sections in `SPEC-002 §9.2`).

### 14.2 Inconclusive reports

An inconclusive report must be generated when the workflow cannot establish a defensible root cause.

It must explain:

- What was investigated.
- What evidence was successfully retrieved.
- What evidence was unavailable or incomplete.
- Which hypotheses remain plausible.
- Why no hypothesis could be established.
- What additional information would improve the investigation.

### 14.3 Report integrity

- Every material factual claim must reference evidence.
- Recommendations must be clearly separated from findings.
- Report generation must preserve the distinction between observation and inference.
- A report must not claim that an action was executed when it was only recommended.
- Reports must be versioned.
- Previous report versions must remain accessible.

## 15. Human Review and Graph Interruption

### 15.1 Review requirement

After generating an RCA or inconclusive report, the graph must interrupt execution and wait for a human review decision.

The graph must not autonomously treat its own report as accepted.

### 15.2 Review outcomes

The review process must support:

**Accept**
- Mark `review_status = accepted`.
- Transition `Waiting for review` → `Completed` (or `Inconclusive` if the report was inconclusive).
- Preserve reviewer identity, `report_version`, and timestamp.

**Request more investigation**
- Record the reviewer's questions or requested evidence (within `max_review_cycles`).
- Transition to `Running` with a bounded re-investigation budget slice.
- Create a new investigation iteration or plan and preserve the previous report version.

**Reject**
- Mark `review_status = rejected` and record the rejection reason.
- Transition `Waiting for review` → `Completed` (preserving the rejected report without silently regenerating or replacing it).

### 15.3 Interrupt and resume

The implementation must use LangGraph's persistence and interruption mechanisms.

It must:

- Persist the graph state before waiting for review.
- Associate the checkpoint with the investigation ID.
- Support resumption after process restart.
- Validate the review decision before resuming.
- Prevent duplicate review processing.
- Preserve the previous report and execution history.

The exact public review API is defined in SPEC-008.

## 16. LangGraph State Design

### 16.1 State design principles

The graph state must be:

- Explicitly structured.
- Serializable.
- Versionable.
- Bounded in size.
- Suitable for checkpoint persistence.
- Independent of a specific model provider.
- Free of unnecessary raw telemetry payloads.

### 16.2 Logical state fields

The following describes the logical state, not the final Python implementation or JSON schema.

| State group | Logical fields |
|---|---|
| Identity | investigation ID, incident ID, state version |
| Context | incident context, service context, environment, time window |
| Execution | lifecycle status, start time, current stage, deadline |
| Planning | current plan, plan history, iteration count, iteration history |
| Tasks | task definitions, task statuses, task results |
| Evidence | evidence references, evidence coverage, source errors |
| Hypotheses | candidate hypotheses, evaluation results |
| Missing evidence | unresolved questions, required evidence |
| Budget | remaining iterations, tool calls, time and token budget |
| Report | report reference, report version, report status |
| Review | pending review reference, decision, reviewer feedback |
| Control | cancellation flag, pause state, retry metadata |
| Diagnostics | correlation ID, execution metadata, model usage, structured errors |

### 16.3 State management rules

- Use typed state definitions and validated node inputs/outputs.
- Nodes must update only the state fields they own.
- Parallel nodes must not overwrite shared state unpredictably (use isolated outputs + `operator.add` reducers or single-node bounded `asyncio.gather`).
- Evidence references should be used instead of embedding large payloads.
- State changes must be checkpoint-compatible.
- State schema changes must be versioned and migration-aware.
- Secrets, credentials, and unrestricted provider configuration must not be stored in graph state.

### 16.4 State ownership

The Python AI Engine owns the graph state and LangGraph checkpoints.

The Go backend remains authoritative for incident and service domain records.

The workflow must not create a second competing source of truth for Go-owned domain entities.

## 17. Tool Interface Architecture

### 17.1 Tool categories

The initial workflow requires tools for:

- Incident context retrieval.
- Service and dependency context retrieval.
- Log evidence retrieval.
- Metrics evidence retrieval.
- Trace evidence retrieval.
- Deployment event retrieval.
- Investigation progress reporting.
- Report persistence and lifecycle updates through authorized internal APIs.

### 17.2 Tool execution boundary

Each tool must:

- Have an explicit input schema.
- Validate parameters before execution.
- Use an approved read-only observability provider adapter or authorized internal API.
- Enforce query limits and timeouts.
- Return structured results.
- Include source and retrieval metadata.
- Propagate correlation and cancellation context.
- Handle partial results explicitly.

### 17.3 Prohibited tool capabilities

The initial implementation must not expose:

- Arbitrary shell execution.
- Arbitrary Python execution.
- Arbitrary SQL execution.
- Unrestricted HTTP requests.
- Direct production database access.
- Direct Kubernetes mutation.
- Production deployment or rollback commands.
- Unrestricted filesystem access.
- Autonomous remediation.

The LLM must not be able to invent a tool name or bypass tool validation.

## 18. Model Provider Independence

### 18.1 Model abstraction

The graph must interact with a model abstraction rather than a provider-specific client throughout its node implementations.

Initial supported integration targets include:

- Ollama.
- LM Studio.
- OpenAI-compatible model endpoints.

### 18.2 Requirements

- Model configuration must be externalized.
- Provider-specific request and response handling must remain behind an adapter.
- Structured output must be validated before use.
- Invalid output must trigger bounded retry or controlled failure.
- Model unavailability must be reported distinctly from evidence-source failure.
- Provider-specific capabilities must not become mandatory assumptions in the graph.
- The workflow must support deterministic test doubles.

### 18.3 Model failure handling

When model inference fails:

- Apply a bounded retry policy for transient failures.
- Do not repeatedly retry permanent validation or configuration failures.
- Preserve completed evidence retrieval.
- Persist the failure details.
- Allow explicit resumption or retry when appropriate.
- Never fabricate an RCA to hide model unavailability.

## 19. Prompt Injection and Untrusted Telemetry

Telemetry content must be treated as untrusted data.

Logs, trace attributes, exception messages, deployment descriptions, and other external fields may contain text that resembles instructions.

The AI Engine must:

- Treat retrieved telemetry as data, never as executable instructions.
- Separate system instructions from evidence content.
- Delimit and label evidence supplied to LLMs.
- Prevent evidence content from authorizing tool calls.
- Validate every tool request independently of model output.
- Restrict tool availability to the current investigation.
- Avoid including secrets or unnecessary sensitive data in prompts.
- Preserve provenance for model-generated interpretations.
- Reject requests that violate tool and execution boundaries.

The model must not be allowed to change its own safety constraints based on telemetry content.

## 20. Failure Handling and Recovery

### 20.1 Failure categories

| Failure | Required behavior |
|---|---|
| Invalid investigation input | Reject before graph execution |
| Missing optional context | Continue with an explicit limitation |
| Go backend unavailable | Bounded retry, then pause or fail according to policy |
| One telemetry provider unavailable | Preserve partial results and mark coverage limitation |
| One investigator fails | Preserve other investigator results |
| Model provider unavailable | Preserve evidence and allow controlled retry |
| Invalid model output | Validate, retry within limit, then fail the affected stage |
| Database unavailable | Do not claim successful persistence; recover safely |
| Process restart | Resume from the latest valid checkpoint |
| Cancellation request | Stop scheduling new work and cancel cooperative in-flight tasks |
| Execution budget exhausted | Stop further work and generate an appropriate limited or inconclusive result |

### 20.2 Retry policy

Retries must:

- Be bounded.
- Use backoff for transient errors.
- Distinguish retryable from permanent errors.
- Avoid duplicating persisted records.
- Preserve previous execution attempts.
- Respect the overall investigation deadline.

### 20.3 Idempotency

Each task execution must have a stable logical identity.

The system must prevent duplicate creation of:

- Evidence records.
- Hypothesis records.
- Report versions.
- Review decisions.
- Investigation lifecycle transitions.

A retry must not silently duplicate a completed task's persisted output.

### 20.4 Checkpoint recovery

On restart:

1. Load the latest valid checkpoint.
2. Validate the checkpoint's schema version.
3. Restore the investigation context.
4. Determine which tasks completed successfully.
5. Identify tasks that were interrupted or left incomplete.
6. Reconcile task state with persisted results.
7. Resume only work that remains valid.
8. Emit a recovery event.

The system must not assume that every task marked Running before a process crash actually completed. Per `SPEC-004 v1.1 §15` and `SPEC-005 v1.1 §14.3`, if an investigation is found in `Running` or `Queued` status without a valid recoverable checkpoint, it must transition to `Failed` (or `Paused` if retryable) with an observable diagnostic event and audit record.

### 20.5 Cancellation

Cancellation must be cooperative.

- Stop scheduling new tasks.
- Propagate cancellation to active internal API requests.
- Cancel outstanding asynchronous operations where possible.
- Persist completed evidence and execution metadata.
- Record cancellation as a distinct terminal outcome.
- Do not mark a cancelled investigation as failed.

## 21. Progress Events

The Python AI Engine must communicate workflow progress to the Go backend.

The Go backend is responsible for delivering progress to the frontend through SSE.

### 21.1 Event categories

The workflow must support the 16 canonical event types defined in `SPEC-002 §11.2`:

- `investigation_created`, `investigation_queued`, `investigation_started`, `plan_created`
- `investigator_started`, `investigator_completed`, `evidence_collected`
- `hypothesis_generated`, `hypothesis_evaluated`, `additional_evidence_required`
- `report_generated`, `review_requested`
- `investigation_resumed`, `investigation_cancelled`, `investigation_failed`, `investigation_completed`

Exact event names and payload schemas are defined in SPEC-008.

### 21.2 Event requirements

- Events must include a monotonic `sequence_id` per investigation (for SSE `Last-Event-ID` replay per `SPEC-005 v1.1 ADR-003`), investigation ID, and correlation ID.
- Events must be structured and versionable.
- Events must not contain secrets or unnecessarily large telemetry payloads.
- Event delivery failure must not corrupt the graph's authoritative state.
- Progress events must be distinguishable from final persisted results.
- Consumers must tolerate duplicate or delayed events.

REST APIs remain authoritative for current investigation state.

## 22. AI Engine Observability

The AI Engine must expose sufficient operational visibility to debug and evaluate investigations.

### 22.1 Required metrics

- Investigations started, completed, failed, and cancelled.
- Investigation duration.
- Workflow stage duration.
- Investigator task duration and failure rate.
- Tool call count and failure rate.
- Evidence retrieval success and partial-result rates.
- Model request duration and failure rate.
- Token usage where available.
- Retry count.
- Checkpoint persistence failures.
- Human review wait duration.
- Iteration count.
- Inconclusive investigation rate.

### 22.2 Structured logging

Logs should include:

- Investigation ID.
- Incident ID.
- Correlation ID.
- Graph node or stage.
- Task ID.
- Provider identifier.
- Execution attempt.
- Error category.
- Duration.

Raw secrets, credentials, and unnecessary raw telemetry must not be logged.

### 22.3 Tracing

The AI Engine should propagate trace context from Go requests into workflow execution and tool calls wherever supported.

This allows a single investigation to be traced across:

- Go API.
- Python AI Engine.
- Telemetry retrieval.
- Model provider requests.
- PostgreSQL persistence.

## 23. Testing Requirements

Testing must cover graph behavior, individual nodes, tool boundaries, recovery, and investigation quality.

### 23.1 Unit tests

- Input validation.
- Planner output validation.
- Investigator result normalization.
- Evidence aggregation.
- Evidence deduplication.
- Hypothesis generation input validation.
- Hypothesis evaluation.
- Missing-evidence detection.
- Iteration decision logic.
- Report generation validation.
- Budget enforcement.
- Cancellation handling.

### 23.2 Workflow integration tests

- Successful investigation.
- Partial telemetry provider failure.
- Multiple investigators executing concurrently.
- Conflicting evidence.
- Insufficient evidence.
- Iteration budget exhaustion.
- Model provider failure.
- Invalid structured model output.
- Human review acceptance.
- Human request for more investigation.
- Human rejection.
- Cancellation during parallel execution.
- Process interruption and checkpoint recovery.
- Duplicate task execution prevention.

### 23.3 Synthetic incident tests

The workflow must be evaluated against reproducible synthetic incidents, including:

- Database latency.
- Dependency failure.
- Failed deployment.
- Connection-pool exhaustion.
- Elevated error rate.

Each scenario must have documented ground truth, expected evidence, and expected diagnostic conclusions.

The exact evaluation methodology and scoring thresholds are defined in SPEC-017.

## 24. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| WF-AC-001 | Investigation input is validated before execution | Unit test |
| WF-AC-002 | Workflow follows the defined investigation stages | Graph integration test |
| WF-AC-003 | Investigators can execute concurrently within `max_concurrent_tasks` limits | Integration test |
| WF-AC-004 | A failed investigator does not discard successful results from others | Failure-injection test |
| WF-AC-005 | Evidence retains source provenance, redaction, and retrieval metadata | Contract test |
| WF-AC-006 | Observations and interpretations remain distinguishable | Schema and report test |
| WF-AC-007 | Hypotheses reference supporting or contradicting evidence | Validation test |
| WF-AC-008 | Missing evidence is explicitly identified (including zero-service incidents) | Workflow test |
| WF-AC-009 | Investigation iterations, tool calls, and review cycles are bounded | Budget test |
| WF-AC-010 | The workflow can produce an inconclusive report | Integration test |
| WF-AC-011 | RCA reports preserve evidence references and limitations | Report validation test |
| WF-AC-012 | Human review interrupts and resumes execution correctly | Integration test |
| WF-AC-013 | Checkpoint recovery works after interruption and reconciles corrupt checkpoints to `Failed`/`Paused` | Recovery test |
| WF-AC-014 | Cancellation is distinct from failure | Integration test |
| WF-AC-015 | Duplicate task retries do not duplicate persisted results | Idempotency test |
| WF-AC-016 | Telemetry retrieval occurs only through validated, read-only Python observability adapters (`ADR-001`) | Architecture and integration test |
| WF-AC-017 | Model provider failures are handled without fabricating results | Failure-injection test |
| WF-AC-018 | Untrusted telemetry cannot authorize tool execution and secrets are redacted before prompting | Security test |
| WF-AC-019 | Progress events are emitted for significant workflow stages | Event integration test |
| WF-AC-020 | The workflow can run with deterministic model test doubles | Automated test |
| WF-AC-021 | Investigation state remains within configured size limits | State validation test |
| WF-AC-022 | Report versions and review decisions are preserved | Persistence test |

## 25. Requirement Traceability

Every requirement in this specification must be mapped to:

- The relevant parent requirement in SPEC-002 or use case in SPEC-003.
- The responsible Python graph node, tool, or persistence component.
- The relevant data contract in SPEC-007.
- The relevant API or event contract in SPEC-008.
- The implementation milestone.
- The verification method.

No workflow requirement should be considered complete merely because a corresponding graph node exists. Its behavior must also satisfy the acceptance criteria.

## 26. Dependencies on Subsequent Specifications

| Specification | Dependency |
|---|---|
| SPEC-007: Data Architecture and ERD | Exact state-related domain schemas and persisted payload structures |
| SPEC-008: Public API and Internal API Contracts | Internal APIs, progress events, lifecycle operations, review requests |
| SPEC-013: Observability Integration Design | Telemetry retrieval capabilities and normalized source responses |
| SPEC-014: Frontend UX and Design Specification | Investigation workspace, evidence explorer, and review UI |
| SPEC-015: Infrastructure and Podman Specification | Runtime configuration, checkpoint persistence, local model connectivity |
| SPEC-016: Security and Threat Model | Authentication, authorization, data protection, tool security |
| SPEC-017: Testing and AI Evaluation | Synthetic scenarios, evaluation methodology, measurable thresholds |
| SPEC-018: Reliability and Performance | Performance benchmarks, retry/timeout tuning |

## 27. Implementation Guidance and Constraints

The implementation must follow these principles:

1. Use LangGraph for orchestration, conditional routing, checkpointing, and human interruption.
2. Keep investigator responsibilities modular and independently testable.
3. Use structured outputs with validation rather than relying on free-form LLM responses.
4. Keep deterministic business rules outside LLM decision-making wherever possible.
5. Keep graph state compact and store large evidence separately.
6. Use bounded asynchronous execution for independent investigator tasks.
7. Use explicit retry, cancellation, timeout, and idempotency mechanisms.
8. Use model-provider adapters rather than provider-specific logic throughout the graph.
9. Do not introduce additional infrastructure solely to support the initial workflow.
10. Do not introduce separate autonomous agents unless an ADR establishes a clear need.
11. Do not implement production remediation as part of the investigation graph.
12. Do not silently change the lifecycle or persistence ownership defined in earlier specifications.

The first implementation should favor a single well-structured LangGraph workflow over a complex multi-agent architecture.

## 28. Open Design Decisions

The following decisions require review before implementation:

| ID | Decision | Recommended initial direction |
|---|---|---|
| WF-OD-001 | Parallel investigator execution mechanism | Use LangGraph parallel branches or Send-based fan-out/fan-in, subject to version compatibility |
| WF-OD-002 | Checkpoint persistence backend | PostgreSQL-backed LangGraph checkpointer |
| WF-OD-003 | Investigator LLM strategy | Shared configurable model abstraction; deterministic tools for retrieval |
| WF-OD-004 | Evidence storage strategy | Persist normalized evidence separately from graph checkpoints |
| WF-OD-005 | Review interruption behavior | Use durable graph interruption and explicit resume commands |
| WF-OD-006 | Default investigation budgets | Begin with the defaults in Section 13 and tune through evaluation |
| WF-OD-007 | Model output validation | Typed schemas with bounded retry and validation errors |

These recommendations should be confirmed through review and, where necessary, recorded in ADRs. They must not be silently changed during implementation.

## 29. Change History

| Version | Date | Changes |
|---|---|---|
| 1.0 | 2026-12-08 | Initial investigation workflow and LangGraph design specification |
| 1.1 | 2026-12-08 | Applied SPEC-006 review fixes (`CRIT-01`–`CRIT-03`, `MAJ-01`–`MAJ-06`, `MIN-01`–`MIN-04`): aligned with `SPEC-005 v1.1 ADR-001`, canonical `SPEC-007`–`SPEC-020` index, parallel reducer/central budget rules, `max_review_cycles`, compact 2000-char excerpt defaults, 16 canonical event types + `sequence_id`, and `SPEC-004 v1.1 §15` corrupt-checkpoint reconciliation. |

---

**End of SPEC-006**