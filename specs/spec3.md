# SPEC-003: Use Cases and User Journeys

| Metadata | Value |
|---|---|
| Document ID | SPEC-003 |
| Title | Use Cases and User Journeys |
| Version | 1.1 |
| Status | Initial Specification |
| Parent Documents | SPEC-001, SPEC-002 |
| Last Updated | 2026-12-06 |
| Target Path | `docs/00-overview/use-cases.md` |

---

## 1. Purpose

This document describes how SentinelAI users and external systems interact with the product.

It translates the product vision and Software Requirements Specification (SRS) into actor-oriented workflows, including:

- Actor goals and responsibilities.
- Preconditions and triggers.
- Main success flows.
- Alternative and failure flows.
- Postconditions.
- Relevant business rules and requirements.
- User journey boundaries and acceptance expectations.

This document defines expected product behavior, not implementation details. API contracts, database schemas, UI specifications, and LangGraph workflow design will be covered by subsequent specifications.

## 2. Scope and Assumptions

### 2.1 MVP assumptions

The following assumptions apply unless explicitly revised through an Architecture Decision Record or specification change:

1. SentinelAI MVP targets an individual engineer or a small engineering team using a self-hosted deployment.
2. MVP uses a single-user/local administrative model. Full multi-user authentication, organization management, and RBAC are deferred.
3. Investigations are initiated manually by an engineer.
4. Automatic alert-triggered investigation is a future capability.
5. SentinelAI operates in read-only mode against production observability systems.
6. Grafana LGTM is the initial observability integration.
7. The AI model provider is configurable, with local inference supported.
8. A telemetry provider may be unavailable independently of other providers.
9. An investigation can finish with an inconclusive result. It must not fabricate a root cause to satisfy the workflow.
10. Human review is part of the investigation lifecycle.

### 2.2 Actors

| Actor | Description |
|---|---|
| Engineer | Primary user who creates incidents, starts investigations, and reviews results. |
| Administrator | Configures SentinelAI, model providers, and observability connections. In MVP, may be the same person as the Engineer. |
| Observability Provider | Supplies logs, metrics, traces, and related telemetry. |
| AI Model Provider | Supplies model inference capabilities. |
| SentinelAI AI Engine | Plans and executes investigations and produces hypotheses and RCA reports. |
| Synthetic Demo Platform | Generates controlled incidents and telemetry for testing and evaluation. |

## 3. Use Case Overview

| ID | Use Case | Primary Actor | Priority |
|---|---|---|---|
| UC-001 | Initial Application Setup | Administrator | P0 |
| UC-002 | Configure Observability Provider | Administrator | P0 |
| UC-003 | Configure AI Model Provider | Administrator | P0 |
| UC-004 | Register and Manage a Service | Administrator / Engineer | P0 |
| UC-005 | Create an Incident | Engineer | P0 |
| UC-006 | Start an Investigation | Engineer | P0 |
| UC-007 | Execute an Investigation | SentinelAI AI Engine | P0 |
| UC-008 | Monitor Investigation Progress | Engineer | P0 |
| UC-009 | Inspect Evidence | Engineer | P0 |
| UC-010 | Review Root-Cause Hypotheses | Engineer | P0 |
| UC-011 | View RCA Report | Engineer | P0 |
| UC-012 | Review an Investigation | Engineer | P0 |
| UC-013 | Resume an Interrupted Investigation | Engineer | P0 |
| UC-014 | Cancel an Investigation | Engineer | P0 |
| UC-015 | Handle Partial Telemetry Failure | SentinelAI AI Engine | P0 |
| UC-016 | Handle AI Provider Failure | SentinelAI AI Engine | P0 |
| UC-017 | Run Synthetic Incident Evaluation | Administrator | P0 |
| UC-018 | Manage Incident Lifecycle | Engineer | P0 |

P0 represents functionality required for the initial usable MVP. P1 represents functionality that can follow the initial end-to-end workflow.

## 4. Detailed Use Cases

### UC-001: Initial Application Setup

**Primary actor:** Administrator  
**Priority:** P0

**Goal:** Make a fresh SentinelAI installation ready for configuration and use.

**Preconditions:**
- SentinelAI has been deployed.
- Required core application services are running.

**Trigger:** Administrator opens SentinelAI for the first time.

**Main flow:**

1. Administrator opens the SentinelAI web interface.
2. SentinelAI checks the availability of its core components, including the configured relational database.
3. The application displays setup status.
4. Administrator is guided to configure the initial observability provider and AI model provider.
5. SentinelAI validates the required configuration.
6. SentinelAI displays the operational readiness status.
7. The application becomes ready for normal use.

**Alternative flows:**

- A core service is unavailable: show the affected component and its health status.
- Database initialization fails: show a clear setup error without claiming successful initialization.
- No model provider is configured: allow setup to continue where possible, but indicate that investigations cannot run.

**Postconditions:**
- Application configuration is persisted.
- The application reports its readiness accurately.

**Related requirements:** FR-001–FR-006, OPS-001, ERR-001.

### UC-002: Configure Observability Provider

**Primary actor:** Administrator  
**Priority:** P0

**Goal:** Connect SentinelAI to an existing Grafana LGTM environment.

**Preconditions:**
- SentinelAI is running.
- The administrator has the required provider endpoint and access credentials.

**Trigger:** Administrator opens provider configuration.

**Main flow:**

1. Administrator selects Grafana LGTM.
2. Administrator supplies the required Grafana, Loki, Prometheus, and Tempo connection details.
3. Administrator configures authentication and relevant TLS settings.
4. Administrator saves the configuration.
5. SentinelAI validates the configured endpoints.
6. SentinelAI records the health status of each configured provider.
7. The interface displays successful, failed, or unverified connections.

**Alternative flows:**

- One provider is unavailable: save valid configuration and identify the unavailable component.
- Credentials are invalid: display an authentication error without exposing credentials.
- Endpoint is malformed: reject the invalid configuration.
- A provider is reachable but lacks required permissions: display a permission-related diagnostic.

**Postconditions:**
- Provider configuration is stored securely.
- Provider health is available to the investigation subsystem.
- No production data is modified.

**Related requirements:** FR-040–FR-048, SR-001–SR-003, SR-013, AC-002.

### UC-003: Configure AI Model Provider

**Primary actor:** Administrator  
**Priority:** P0

**Goal:** Configure the model provider used by the AI investigation engine.

**Preconditions:**
- SentinelAI is running.
- A compatible model endpoint is available or can be configured.

**Trigger:** Administrator opens model configuration.

**Main flow:**

1. Administrator selects a supported model provider.
2. Administrator supplies its endpoint and required credentials.
3. Administrator selects the model identifier.
4. Administrator configures applicable inference parameters.
5. SentinelAI validates connectivity and model availability.
6. SentinelAI records the provider status.
7. The administrator can use the configured provider for investigations.

**Alternative flows:**

- Provider is unreachable: configuration is retained only if validation policy permits, with an explicit unhealthy status.
- Model identifier is invalid: show a validation error.
- Authentication fails: show a safe diagnostic without exposing secrets.
- Provider responds with an unsupported format: report compatibility failure.

**Postconditions:**
- Model provider configuration is persisted securely.
- Model availability is visible to the administrator.

**Related requirements:** FR-140–FR-147, SR-001–SR-003, NFR-043.

### UC-004: Register and Manage a Service

**Primary actor:** Administrator / Engineer  
**Priority:** P0

**Goal:** Register, update, activate, or deactivate an application service so incidents can be associated with its telemetry.

**Preconditions:**
- SentinelAI is initialized.
- The observability provider is configured.

**Trigger:** Administrator or Engineer opens the service registry.

**Main flow:**

1. Actor supplies a service name and description.
2. Actor supplies the relevant telemetry identifiers.
3. Actor optionally provides environment and dependency information.
4. SentinelAI validates the supplied values.
5. SentinelAI creates or updates the service record with active status.
6. The service becomes available for incident association.

**Alternative flows:**

- Required identifiers are missing: explain which fields are required.
- A duplicate service identifier is detected: explain the conflict.
- The service has no telemetry yet: permit registration while indicating that evidence may be unavailable.
- Actor updates telemetry identifiers or deactivates/reactivates a service: persist the updated status, record an audit event, and exclude deactivated services from new incident associations while preserving historical links.

**Postconditions:**
- Service record is persisted.
- Its telemetry mapping and active status are available to investigations.

**Related requirements:** FR-030–FR-037, SR-010.

### UC-005: Create an Incident

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Record an operational incident for investigation.

**Preconditions:**
- SentinelAI is operational.
- At least one service is registered, unless the incident is explicitly allowed to remain unassociated.

**Trigger:** Engineer selects Create Incident.

**Main flow:**

1. Engineer supplies an incident title.
2. Engineer provides a description of the observed problem.
3. Engineer selects the affected service or services.
4. Engineer selects severity.
5. Engineer provides the approximate incident start time and, where known, end time.
6. Engineer optionally supplies relevant context, such as a suspected deployment or observed symptoms.
7. SentinelAI validates the incident information.
8. SentinelAI creates the incident with Open status.
9. The incident appears in the incident list.

**Alternative flows:**

- Required information is missing: display validation errors.
- Invalid time range is supplied: reject the input.
- Service is unavailable or unknown: explain the association problem.
- Similar incidents exist: optionally display possible duplicates without automatically merging them.

**Postconditions:**
- Incident is stored.
- No investigation starts automatically.

**Related requirements:** FR-010–FR-015, BR-001, AC-001.

### UC-006: Start an Investigation

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Start an AI-assisted investigation for an existing incident.

**Preconditions:**
- Incident exists.
- Incident has sufficient context to initiate investigation.
- Required core services are operational.

**Trigger:** Engineer selects Start Investigation.

**Main flow:**

1. Engineer opens an incident.
2. Engineer reviews its context.
3. Engineer selects Start Investigation.
4. SentinelAI validates investigation prerequisites.
5. SentinelAI creates an investigation record.
6. The investigation is queued for execution.
7. SentinelAI dispatches the investigation request to the AI Engine.
8. The interface displays the investigation status.

**Alternative flows:**

- Another active investigation exists: apply the configured concurrency policy and explain whether a new investigation can be started (rejecting duplicate dispatch for the same investigation ID).
- Model provider is unavailable: do not silently start an unusable investigation; report the failure or retain a `Pending` state according to the defined dispatch policy.
- Observability providers are unavailable: allow execution only if the configured minimum prerequisites are met; report missing providers.
- Incident has zero associated services: allow execution only if sufficient contextual clues exist, or record the missing service scope in the plan and resulting report.
- Dispatch fails: preserve the investigation record in `Failed` or `Pending` state and allow safe retry.

**Postconditions:**
- An investigation record exists in `Pending`, `Queued`, or `Running` status.
- Its execution lifecycle is observable.
- Duplicate dispatch must not create duplicate logical investigations.

**Related requirements:** FR-019, FR-090–FR-097, BR-001, BR-002, BR-012, ERR-008, AC-005.

### UC-007: Execute an Investigation

**Primary actor:** SentinelAI AI Engine  
**Supporting actors:** Observability Provider, AI Model Provider  
**Priority:** P0

**Goal:** Investigate an incident using available telemetry and produce evidence-backed root-cause hypotheses.

**Preconditions:**
- Investigation has been accepted for execution.
- Incident context and service mapping are available.
- AI Engine is operational.

**Trigger:** AI Engine receives an investigation request.

**Main flow:**

1. AI Engine loads the investigation context.
2. The planner classifies the incident and defines an initial investigation plan.
3. The planner identifies relevant services, time windows, and telemetry sources.
4. Specialized investigation responsibilities retrieve relevant logs, metrics, traces, and deployment context where available.
5. Evidence is normalized and associated with source references and timestamps.
6. Evidence is aggregated.
7. The hypothesis generator creates candidate root causes.
8. The hypothesis evaluator checks each candidate against supporting and contradicting evidence.
9. The planner determines whether additional investigation is needed.
10. If additional evidence is required and the investigation budget permits, the workflow performs another bounded investigation cycle.
11. The AI Engine generates an RCA report or an inconclusive result.
12. The final state is persisted.
13. The Engineer is notified through investigation events.

**Alternative flows:**

- One telemetry provider fails: continue with available sources and record the failure.
- All useful telemetry is unavailable: transition to `Inconclusive` and produce an explicit inconclusive result.
- Untrusted or sensitive telemetry is retrieved: treat telemetry content strictly as untrusted data (never as instructions) and apply configured secret/PII redaction before persistence or model prompting.
- The model produces invalid structured output: validate, retry within limits, or transition to `Failed` safely.
- The workflow exceeds its execution budget (iteration, tool-call, duration, or evidence-size limit): stop further investigation, record the budget limitation, and produce a partial or `Inconclusive` outcome.
- The process is interrupted: persist recoverable state and expose `Running`/`Paused` lifecycle status for recovery.
- Conflicting evidence exists: retain the conflict and avoid presenting an unsupported definitive conclusion.

**Postconditions:**
- Evidence and source references are persisted.
- Hypotheses reference evidence.
- Investigation reaches `Waiting for review`, `Completed`, or `Inconclusive` with an RCA report or explicit inconclusive outcome.
- Investigation state is recoverable.

**Related requirements:** FR-050–FR-059, FR-070–FR-080, FR-110–FR-138, FR-146, BR-003–BR-015, SR-005–SR-009, AIQ-001–AIQ-010, AC-003–AC-008.

### UC-008: Monitor Investigation Progress

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Understand what SentinelAI is doing during an investigation.

**Preconditions:**
- Investigation exists.

**Trigger:** Engineer opens the investigation view.

**Main flow:**

1. SentinelAI displays the current investigation status.
2. SentinelAI displays the current workflow stage.
3. SentinelAI displays completed and pending investigation activities.
4. SentinelAI displays telemetry provider health and retrieval outcomes.
5. SentinelAI streams progress events to the interface.
6. Engineer can navigate to available evidence and hypotheses.

**Alternative flows:**

- Event stream disconnects: the interface reconnects (replaying missed events via sequence ID where supported) or refreshes authoritative state from the backend state endpoint.
- Investigation has reached `Completed` or `Inconclusive`: display final results.
- Investigation is `Paused` or `Waiting for review`: display the reason and available user actions.

**Postconditions:**
- Engineer has an up-to-date view of investigation progress.
- Progress events do not replace persisted investigation state as the source of truth.

**Related requirements:** FR-180–FR-186, FR-210–FR-215, NFR-005, NFR-053, ERR-014, AC-011.

### UC-009: Inspect Evidence

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Inspect the telemetry supporting an investigation.

**Preconditions:**
- Investigation has collected at least one evidence item.

**Trigger:** Engineer opens the evidence explorer.

**Main flow:**

1. SentinelAI displays evidence associated with the investigation.
2. Engineer filters evidence by type, service, time range, and source.
3. Engineer opens an evidence item.
4. SentinelAI displays its summary, source, timestamp, service association, and provenance.
5. SentinelAI displays a reference to the originating telemetry record or provider query where available.
6. Engineer can navigate from evidence to the hypotheses that reference it.

**Alternative flows:**

- Original telemetry is no longer available: display the stored evidence snapshot and indicate that the source cannot currently be retrieved.
- Evidence is truncated or summarized: clearly distinguish the stored representation from the original payload.
- Provider access fails: display the retrieval failure without deleting stored evidence.

**Postconditions:**
- Engineer can inspect the evidence and understand its origin.
- Evidence remains separate from AI-generated conclusions.

**Related requirements:** FR-070–FR-080, FR-220–FR-223, NFR-051, BR-004, BR-005.

### UC-010: Review Root-Cause Hypotheses

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Understand and compare possible root causes.

**Preconditions:**
- Investigation has generated at least one hypothesis.

**Trigger:** Engineer opens the hypothesis view.

**Main flow:**

1. SentinelAI displays candidate root-cause hypotheses.
2. Each hypothesis includes a description and reasoning summary.
3. SentinelAI displays supporting evidence.
4. SentinelAI displays contradicting evidence.
5. SentinelAI identifies missing or inconclusive evidence.
6. SentinelAI displays uncertainty and limitations.
7. Engineer compares the hypotheses and their evidence.

**Alternative flows:**

- No credible hypothesis is available: display that no supported root cause has been established.
- Hypotheses conflict: display the conflict and avoid implying that one is definitive.
- Evidence references are unavailable: identify the missing references.

**Postconditions:**
- Engineer can evaluate the hypotheses independently.
- Hypothesis conclusions remain traceable to evidence.

**Related requirements:** FR-130–FR-138, AIQ-001–AIQ-004, BR-005, AC-006.

### UC-011: View RCA Report

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Read a structured explanation of the incident and investigation outcome.

**Preconditions:**
- An RCA report or inconclusive report exists.

**Trigger:** Engineer opens the report.

**Main flow:**

1. SentinelAI displays the incident summary.
2. SentinelAI displays the investigation scope and time window.
3. SentinelAI displays the most likely root cause, where supported.
4. SentinelAI displays supporting and contradicting evidence.
5. SentinelAI displays the impact and relevant timeline.
6. SentinelAI displays contributing factors where supported.
7. SentinelAI displays uncertainty, missing evidence, and investigation limitations.
8. SentinelAI displays recommendations for human consideration.
9. Engineer can navigate to the evidence and hypotheses referenced by the report.

**Alternative flows:**

- The investigation is inconclusive: display an explicit inconclusive report.
- Multiple report versions exist: display the current version and provide access to earlier versions.
- Evidence is unavailable: preserve the report and indicate which references cannot currently be retrieved.

**Postconditions:**
- Engineer can review a versioned RCA report.
- The report does not imply certainty beyond its supporting evidence.

**Related requirements:** FR-150–FR-163, FR-222–FR-225, BR-009, AC-007, AC-008.

### UC-012: Review an Investigation

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Record a human decision about an investigation outcome.

**Preconditions:**
- Investigation is in `Waiting for review`, `Completed`, or `Inconclusive` status.
- A report or investigation result is available.

**Trigger:** Engineer selects a review action.

**Main flow:**

1. Engineer opens the investigation result.
2. Engineer reviews its evidence, hypotheses, and report.
3. Engineer chooses an available action:
   - Accept the result (transitions `Waiting for review` → `Completed`, or preserves `Inconclusive` as accepted).
   - Reject the result (records rejection and transitions `Waiting for review` → `Completed`).
   - Request additional investigation (transitions to `Running` to produce a new report version).
4. Engineer optionally supplies comments or feedback.
5. SentinelAI validates the action and target report version.
6. SentinelAI records the review, logs an audit event, and associates it with the relevant report version.
7. SentinelAI updates the investigation lifecycle according to the selected action without modifying the parent incident's resolution status.

**Alternative flows:**

- Engineer requests more investigation: the investigation transitions to `Running` and generates a new versioned RCA report.
- Engineer rejects the result: rejection and feedback are persisted.
- The report has changed since the review view was loaded: require the engineer to review the latest version before recording a decision.
- Invalid review action: reject the request and explain why.

**Postconditions:**
- Human review is persisted and auditable.
- Review history remains associated with the correct report version.
- Parent incident remains open/investigating until explicitly resolved by an engineer.
- Feedback can be used for future evaluation.

**Related requirements:** FR-162, FR-170–FR-178, FR-224, SR-010, BR-010, BR-014, AC-009.

### UC-013: Resume an Interrupted Investigation

**Primary actor:** Engineer  
**Supporting actor:** SentinelAI AI Engine  
**Priority:** P0

**Goal:** Continue an investigation that was interrupted or paused.

**Preconditions:**
- Investigation exists.
- A recoverable checkpoint is available.
- Investigation is in a resumable state (`Paused`, `Failed`, `Running` after restart, or `Cancelled` via explicit resume per BR-013).

**Trigger:** Engineer selects Resume Investigation, or an approved recovery process resumes it.

**Main flow:**

1. SentinelAI loads the latest valid checkpoint.
2. SentinelAI validates the investigation lifecycle state.
3. SentinelAI identifies completed and pending workflow activities.
4. The AI Engine resumes from the appropriate checkpoint.
5. The workflow continues without duplicating already committed logical results.
6. SentinelAI updates progress and final state.

**Alternative flows:**

- No valid checkpoint exists: explain that safe resumption is unavailable.
- Required provider is still unavailable: resume only if the workflow can safely proceed.
- Investigation is already `Completed` or `Inconclusive`: reject the resume action.
- Investigation was `Cancelled`: resume only upon explicit user resume request (never automatically on startup per BR-013).
- Recovery fails: retain diagnostic information and expose a recoverable `Paused` or `Failed` state.

**Postconditions:**
- Investigation either resumes (`Running`) or remains in a clearly identified non-running state.
- Previously persisted evidence and decisions are not duplicated.

**Related requirements:** FR-096, NFR-010, NFR-011, BR-008, BR-013, ERR-010, AC-010.

### UC-014: Cancel an Investigation

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** Stop an investigation that is no longer required.

**Preconditions:**
- Investigation exists.
- Investigation is in a cancellable state (`Pending`, `Queued`, `Running`, or `Paused`).

**Trigger:** Engineer selects Cancel Investigation.

**Main flow:**

1. SentinelAI requests confirmation where appropriate.
2. Engineer confirms cancellation.
3. SentinelAI records the cancellation request.
4. The AI Engine receives the cancellation signal.
5. Active investigation work is cancelled where supported.
6. SentinelAI persists the final cancellation state.
7. The interface displays the cancellation result.

**Alternative flows:**

- Investigation completes before cancellation is processed: report the completed state accurately.
- Cancellation cannot be delivered immediately: show cancellation as pending until confirmed.
- Investigation is already `Cancelled`: treat the request idempotently.
- Investigation is in a terminal or review state (`Completed`, `Inconclusive`, `Failed`): explain the lifecycle restriction.

**Postconditions:**
- Cancellation is recorded (`Cancelled`) and auditable.
- No new investigation work is intentionally scheduled after confirmed cancellation.
- Previously collected evidence remains available.

**Related requirements:** FR-095, NFR-014, BR-013, ERR-009.

### UC-015: Handle Partial Telemetry Failure

**Primary actor:** SentinelAI AI Engine  
**Supporting actor:** Observability Provider  
**Priority:** P0

**Goal:** Continue useful investigation work when one or more telemetry sources are unavailable.

**Preconditions:**
- Investigation has started.
- At least one telemetry source is configured.

**Trigger:** A telemetry retrieval operation fails, times out, or returns incomplete data.

**Main flow:**

1. The evidence retrieval component detects the failure.
2. It records the provider, operation, and failure category.
3. It applies the configured timeout and retry policy.
4. Other independent evidence retrieval operations continue where possible.
5. The evidence aggregator records which sources succeeded and failed.
6. The planner evaluates whether available evidence is sufficient to continue.
7. The final report identifies unavailable sources and their impact on conclusions.

**Alternative flows:**

- All providers fail: stop evidence-dependent work and produce a clearly limited or inconclusive outcome.
- Partial data is returned: retain usable data and record its limitations.
- Retry budget is exhausted: stop retrying and report the failure.
- A provider recovers during investigation: additional retrieval may occur only within the investigation budget.

**Postconditions:**
- Provider failures are observable.
- Missing telemetry is not interpreted as proof that an event did not occur.
- Available evidence is preserved.

**Related requirements:** FR-057, NFR-015, BR-006, BR-011, ERR-002–ERR-004, AC-004.

### UC-016: Handle AI Provider Failure

**Primary actor:** SentinelAI AI Engine  
**Supporting actor:** AI Model Provider  
**Priority:** P0

**Goal:** Handle unavailable or invalid model responses without corrupting investigation state.

**Preconditions:**
- Investigation has started or is being resumed.
- A model provider is configured.

**Trigger:** An inference request fails or returns an invalid response.

**Main flow:**

1. AI Engine detects the failure.
2. It classifies the error, such as timeout, unavailable provider, authentication failure, rate limit, or invalid output.
3. It applies the permitted retry policy.
4. It validates any response before accepting it into the workflow.
5. It records the failed operation and diagnostic metadata.
6. If recovery succeeds, the workflow continues.
7. If recovery is exhausted, the investigation transitions to `Paused` (when checkpointed for later retry) or `Failed` (when unrecoverable) with a clear explanation.

**Alternative flows:**

- Provider returns malformed structured output: reject it and retry only within configured limits.
- Provider returns a refusal or unsupported response: handle it explicitly rather than treating it as valid RCA content.
- Provider becomes unavailable during a checkpointed workflow: preserve the checkpoint for later recovery.
- Provider fallback is configured: use it only if provider-switching policy explicitly permits it.

**Postconditions:**
- Invalid model output is not accepted as evidence or a final conclusion.
- Investigation state remains consistent.
- Failure is visible and diagnosable.

**Related requirements:** FR-143, FR-147, NFR-016, ERR-005, ERR-006, ERR-013, AIQ-005.

### UC-017: Run Synthetic Incident Evaluation

**Primary actor:** Administrator  
**Supporting actor:** Synthetic Demo Platform  
**Priority:** P0

**Goal:** Evaluate investigation quality using reproducible incident scenarios.

**Preconditions:**
- Synthetic demo platform is available.
- SentinelAI is configured with the required providers.
- An evaluation scenario is available.

**Trigger:** Administrator selects a synthetic incident scenario.

**Main flow:**

1. Administrator selects an evaluation scenario.
2. The synthetic platform initializes the scenario.
3. The platform produces the configured telemetry and incident conditions.
4. Administrator creates or initiates the corresponding SentinelAI investigation.
5. SentinelAI investigates the incident.
6. The evaluation system compares the result against scenario ground truth.
7. SentinelAI records evaluation metrics.
8. Administrator reviews the evaluation result.

**Alternative flows:**

- Scenario initialization fails: mark the evaluation as failed.
- Expected telemetry is missing: mark the affected evaluation dimensions as invalid or incomplete.
- Investigation fails: record the failure separately from root-cause accuracy.
- Model configuration changes: record the model and configuration used for reproducibility.

**Postconditions:**
- Evaluation results are stored.
- Ground truth remains separate from AI-generated conclusions.
- Evaluation metrics can be compared across model and workflow versions.

**Related requirements:** AIQ-007–AIQ-009, AC-012.

### UC-018: Manage Incident Lifecycle

**Primary actor:** Engineer  
**Priority:** P0

**Goal:** View, filter, update, resolve, close, or reopen an incident throughout its operational lifecycle.

**Preconditions:**
- SentinelAI is operational.
- At least one incident exists (for view/update/transition actions).

**Trigger:** Engineer opens the incident list or an incident detail view.

**Main flow:**

1. Engineer lists and filters incidents by status, severity, or affected service.
2. Engineer opens an incident to inspect its details and linked investigation history.
3. Engineer updates permitted incident attributes (title, description, severity, affected services, tags).
4. When remediation is verified externally, Engineer transitions the incident (`Open` / `Investigating` → `Resolved` → `Closed`, or reopens `Resolved` → `Open`).
5. SentinelAI validates the state transition, persists the change, and records an audit event.

**Alternative flows:**

- Invalid state transition (e.g., reopening a `Closed` incident): reject the request with a clear lifecycle error.
- AI investigation completes while incident is `Investigating`: keep the incident in `Investigating` until an engineer explicitly resolves it.

**Postconditions:**
- Incident updates and lifecycle transitions are persisted and auditable.
- Investigation history remains linked to the incident.

**Related requirements:** FR-016–FR-022, SR-010, BR-001, BR-002.

---

## 5. End-to-End User Journeys

### Journey J-001: From Incident to Root Cause

**Actor:** Engineer  
**Goal:** Investigate a production incident and understand its likely root cause.

1. Engineer opens SentinelAI.
2. Engineer selects the affected service.
3. Engineer creates an incident.
4. Engineer starts an investigation.
5. SentinelAI retrieves relevant telemetry.
6. Engineer monitors investigation progress.
7. SentinelAI generates evidence and candidate hypotheses.
8. Engineer inspects the supporting and contradicting evidence.
9. Engineer reviews the RCA report.
10. Engineer accepts, rejects, or requests additional investigation.
11. SentinelAI records the review decision without auto-resolving the incident.
12. Once remediation is verified externally, Engineer explicitly resolves or closes the incident.

**Success outcome:** Engineer receives an evidence-backed explanation or an explicit inconclusive result, with traceable evidence, human review, and human-controlled incident resolution.

### Journey J-002: Investigating an Incident with Missing Telemetry

**Actor:** Engineer  
**Goal:** Understand an incident when one telemetry source is unavailable.

1. Engineer creates an incident.
2. Engineer starts an investigation.
3. SentinelAI detects that one provider is unavailable.
4. SentinelAI continues collecting evidence from other available sources.
5. The investigation records the missing source and its effect.
6. SentinelAI evaluates hypotheses using available evidence.
7. The report identifies the limitation and avoids unsupported certainty.
8. Engineer decides whether to accept the result or request additional investigation.

**Success outcome:** Partial evidence remains useful without hiding provider failures or overstating confidence.

### Journey J-003: Recovering an Interrupted Investigation

**Actor:** Engineer  
**Goal:** Continue an investigation after an interruption.

1. Engineer opens an interrupted investigation.
2. SentinelAI displays its last known state.
3. Engineer selects Resume.
4. SentinelAI loads the latest valid checkpoint.
5. The AI Engine resumes eligible work.
6. Engineer monitors resumed execution.
7. The investigation completes or reports a new recoverable failure.

**Success outcome:** Work resumes without duplicating committed results or losing previously collected evidence.

### Journey J-004: Reviewing an Inconclusive Investigation

**Actor:** Engineer  
**Goal:** Understand why SentinelAI could not establish a root cause.

1. Engineer opens the investigation report.
2. SentinelAI identifies the available evidence.
3. SentinelAI identifies missing or unavailable evidence.
4. SentinelAI explains which hypotheses could not be established.
5. Engineer reviews the investigation limitations.
6. Engineer accepts the inconclusive outcome or requests further investigation.

**Success outcome:** The engineer understands what is known, what is uncertain, and what additional evidence may be required.

### Journey J-005: Preparing SentinelAI for Use

**Actor:** Administrator  
**Goal:** Make a new deployment operational.

1. Administrator starts the core SentinelAI services.
2. Administrator verifies application and database health.
3. Administrator configures Grafana LGTM endpoints.
4. Administrator configures the AI model provider.
5. Administrator validates provider connectivity.
6. Administrator registers an application service.
7. Administrator creates a test incident.
8. Administrator verifies that an investigation can execute successfully.

**Success outcome:** SentinelAI is ready to investigate incidents using the configured telemetry and model providers.

---

## 6. Cross-Cutting Business Rules

The following rules apply across the use cases:

| Rule ID | Rule |
|---|---|
| UC-BR-001 | SentinelAI must not modify production systems during MVP investigations. |
| UC-BR-002 | Every generated hypothesis must reference available supporting or contradicting evidence where applicable. |
| UC-BR-003 | Provider unavailability must not be represented as evidence that an event did not occur. |
| UC-BR-004 | An inconclusive investigation is a valid outcome. |
| UC-BR-005 | Investigation execution must respect configured iteration, time, tool-call, and evidence-size budgets. |
| UC-BR-006 | Investigation progress events are informational; persisted state is authoritative. |
| UC-BR-007 | Review decisions must reference the report version reviewed. |
| UC-BR-008 | Previously committed evidence and investigation results must not be duplicated during retries or recovery. |
| UC-BR-009 | Secrets must not appear in user-visible errors, logs, reports, or evidence. |
| UC-BR-010 | Raw telemetry and AI-generated conclusions must remain distinguishable. |
| UC-BR-011 | Recommendations are advisory and do not authorize production changes. |
| UC-BR-012 | A partial investigation result must identify its limitations and missing sources. |
| UC-BR-013 | AI investigation completion must never automatically resolve or close the parent incident. |
| UC-BR-014 | Telemetry content must be treated as untrusted input and sensitive secrets/PII must be redacted before persistence or LLM prompting. |

## 7. Global Error and Exception Handling

All use cases must follow these principles:

1. Errors must be represented in a structured, machine-readable form internally.
2. User-facing messages must explain the failure and, where possible, the next available action.
3. Retryable and non-retryable failures must be distinguished.
4. Retries must be bounded.
5. Failed operations must not silently corrupt persisted state.
6. External provider errors must not expose credentials or sensitive payloads.
7. Partial success must be represented explicitly.
8. A timeout must not be misrepresented as an empty successful response.
9. User-initiated cancellation must be respected by all cancellable workflow components.
10. Failures must be observable through application logs and operational metrics.

Detailed error codes and API response structures are deferred to the API and integration specifications.

## 8. Use Case Acceptance Criteria

| ID | Acceptance Criterion | Verification Basis |
|---|---|---|
| UC-AC-001 | Given core services are running, when an administrator opens health/setup checks, SentinelAI reports component and database readiness accurately without masking DB failures. | `FR-001–FR-004, ERR-001` |
| UC-AC-002 | Given valid or unreachable Grafana LGTM endpoints, when configured, SentinelAI masks stored secrets and reports per-provider connectivity independently. | `FR-040–FR-048, SR-002, AC-002` |
| UC-AC-003 | Given a model provider configuration, SentinelAI validates connectivity, masks API keys on read, and reports failures without crashing. | `FR-140–FR-147, SR-002` |
| UC-AC-004 | An administrator or engineer can register, update, activate, and deactivate services with telemetry identifiers, and deactivated services are excluded from active queries. | `FR-030–FR-037` |
| UC-AC-005 | An engineer can create an incident with validated UTC time window and severity, rejecting invalid ranges. | `FR-010–FR-015, AC-001` |
| UC-AC-006 | An engineer can manually initiate an investigation; duplicate starts for an active ID are rejected with a conflict response. | `FR-019, FR-097, ERR-008, AC-005` |
| UC-AC-007 | The AI Engine retrieves, redacts, and normalizes telemetry within configured time, tool-call, and snippet-size budgets while preserving provenance. | `FR-050–FR-059, FR-070–FR-079, SR-009, AC-003` |
| UC-AC-008 | Progress events stream live and missed events replay on reconnect (`Last-Event-ID`), while authoritative state remains queryable independently. | `FR-180–FR-186, ERR-014, AC-011` |
| UC-AC-009 | An engineer can filter and inspect evidence items with source provenance, distinct from AI observations. | `FR-078, FR-080` |
| UC-AC-010 | Generated hypotheses cite supporting/contradicting evidence IDs or explicitly declare missing evidence. | `FR-130–FR-138, AC-006` |
| UC-AC-011 | SentinelAI produces a 12-section versioned RCA report or an explicit `Inconclusive` outcome when evidence/budget is insufficient. | `FR-150–FR-163, AC-007, AC-008` |
| UC-AC-012 | Human review decisions bind to a specific `report_version`, log an audit event, and `needs_more_investigation` produces `v+1` without resolving the parent incident. | `FR-170–FR-178, BR-010, AC-009` |
| UC-AC-013 | An interrupted investigation resumes from its last checkpoint without duplicating committed evidence or completed plan steps. | `FR-096, NFR-011, BR-008, AC-010` |
| UC-AC-014 | Cancelling an eligible investigation halts execution cleanly, persists `Cancelled`, and treats repeated cancel requests idempotently. | `FR-095, ERR-009` |
| UC-AC-015 | Partial telemetry failures record structured `ProviderError`s and preserve evidence from healthy providers. | `FR-057, BR-011, AC-004` |
| UC-AC-016 | Malformed or failing AI provider outputs are rejected without saving invalid RCA reports, transitioning to `Paused` or `Failed`. | `ERR-005, ERR-006, ERR-013, AIQ-005` |
| UC-AC-017 | Synthetic evaluation scenarios run end-to-end and score evidence recall, root-cause keywords, and inconclusive accuracy against ground truth. | `AIQ-007–AIQ-009, AC-012` |
| UC-AC-018 | An engineer can list, filter, update, resolve, close, and reopen incidents while invalid transitions are rejected and audited. | `FR-016–FR-022, SR-010` |

## 9. Traceability

Every use case must be linked to:

- One or more SRS requirements.
- Relevant business rules.
- Relevant API operations.
- Relevant UI screens or user interactions.
- Relevant domain entities.
- Verification scenarios and test cases.
- The milestone responsible for implementation.

The detailed traceability matrix will be maintained in a dedicated requirements traceability specification.

No requirement should be considered implemented solely because its happy-path use case works. Alternative flows and relevant failure scenarios must also be verified.

## 10. Dependencies on Subsequent Specifications

The following specifications build on this document, aligned with the canonical index in `SPEC-002 §22`:

| Next Specification | Purpose |
|---|---|
| SPEC-004: System Architecture | Define overall system component architecture. |
| SPEC-005: Architecture Decision Records | Record foundational technical decisions. |
| SPEC-006: Service Boundaries | Define Go, Python, and frontend responsibilities. |
| SPEC-007: Data Architecture and ERD | Define entities, relationships, lifecycle, and persistence. |
| SPEC-008: Public API and Internal API Contracts | Define public and internal API contracts. |
| SPEC-010: Python AI Engine Design | Define Python AI engine modules and execution boundaries. |
| SPEC-011: LangGraph Investigation Workflow | Define LangGraph state, nodes, routing, checkpoints, and budgets. |
| SPEC-012: Evidence and Hypothesis Models | Define evidence, hypothesis, and RCA schemas. |
| SPEC-013: Observability Integration Design | Define Grafana LGTM and OpenTelemetry integration behavior. |
| SPEC-014: Frontend UX and Design Specification | Define screens, navigation, and interaction behavior. |
| SPEC-016: Security and Threat Model | Define secrets, authentication, authorization, and data handling. |
| SPEC-017: Testing and AI Evaluation | Define verification, synthetic scenarios, and quality measurement. |

## 11. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-06 | Initial use cases and user journeys. |
| 1.1 | 2026-12-06 | Applied SPEC-003 review fixes (H-01–H-04, M-01–M-06, L-01–L-02): added UC-018, expanded UC-004, aligned SPEC-004+ index, added SRS IDs and objective acceptance criteria. |