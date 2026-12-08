# SPEC-009: UI/UX and Frontend Architecture

**Document ID:** SPEC-009  
**Version:** 1.1  
**Status:** Draft for Review (Revised per SPEC-009-review.md)  
**Parent Specifications:** SPEC-001, SPEC-002, SPEC-003, SPEC-004, SPEC-005, SPEC-006, SPEC-007, SPEC-008  
**Last Updated:** 2026-12-08  
**Target Path:** `specs/spec9.md` (canonical) / `docs/04-frontend/ui-ux-and-frontend-architecture.md`

---

## 1. Purpose

This specification defines the user experience, frontend architecture, navigation, screen requirements, interaction patterns, and frontend quality standards for SentinelAI.

It translates the product requirements and investigation workflows into a usable interface for engineers investigating production incidents.

This document defines what the frontend must provide and how it interacts with the backend. It does not redefine API contracts, domain entities, evidence schemas, or investigation workflow behavior.

### 1.1 Source of Truth

The following specifications remain authoritative:

| Specification | Frontend dependency |
|---|---|
| SPEC-001 | Product vision, principles, and MVP scope |
| SPEC-002 | Functional and non-functional requirements |
| SPEC-003 | User journeys and use cases |
| SPEC-004 | Domain model, service registry, and lifecycle ownership |
| SPEC-005 | System architecture and service boundaries |
| SPEC-006 | Investigation workflow stages, checkpoints, and review cycles |
| SPEC-007 | Evidence, hypothesis, and RCA data contracts |
| SPEC-008 | REST API, SSE, and event contracts |

If a frontend requirement conflicts with one of these specifications, the conflict must be documented and resolved rather than silently changing the existing contract.

---

## 2. Frontend Objectives

The SentinelAI frontend must:

1. Make incidents and their investigation status easy to understand.
2. Allow engineers to create and manage incidents.
3. Make investigation progress visible without requiring page refreshes.
4. Present evidence with clear provenance and source references.
5. Help engineers compare competing root-cause hypotheses.
6. Present RCA reports with traceable supporting and contradicting evidence.
7. Support human review and feedback.
8. Communicate partial failures and uncertainty honestly.
9. Remain usable when an investigation is running, paused, interrupted, or inconclusive.
10. Provide a coherent interface for local self-hosted deployment.

### 2.1 UX Principles

- **Evidence before conclusions:** Show the evidence supporting a hypothesis rather than presenting an unsupported AI conclusion.
- **Explainability:** Distinguish facts, hypotheses, inferences, and recommendations.
- **Progressive disclosure:** Show important information first and allow deeper inspection when needed.
- **Operational clarity:** Make current state, errors, and next actions obvious.
- **Human control:** Engineers remain responsible for reviewing and accepting RCA conclusions.
- **Honest uncertainty:** Never imply that missing telemetry proves the absence of a problem.
- **Consistency:** Use common interaction patterns across incidents, investigations, evidence, and reports.
- **Resilience:** A disconnected browser must not interrupt a backend investigation.

---

## 3. Target Users and Primary Tasks

### 3.1 Primary Personas

| Persona | Primary goal |
|---|---|
| SRE / Reliability Engineer | Investigate incidents and identify root causes |
| Backend Engineer | Understand service failures and dependency issues |
| Platform Engineer | Correlate infrastructure, deployment, and telemetry signals |
| Engineering Lead | Review RCA reports and understand incident impact |

The MVP is optimized for an engineer operating a local SentinelAI installation.

Multi-user administration, enterprise RBAC, and tenant-specific interfaces are outside the initial scope.

### 3.2 Primary User Journey

The primary experience follows this sequence:

1. Open the SentinelAI dashboard.
2. Review active and recent incidents.
3. Create an incident or open an existing one.
4. Start an investigation.
5. Monitor investigation progress.
6. Inspect collected evidence.
7. Compare generated hypotheses.
8. Review the RCA report.
9. Accept, reject, or request further investigation.
10. Return to the incident and review its updated status.

The interface must allow navigation between these steps without losing the relevant incident or investigation context.

---

## 4. Frontend Technology and Architecture

### 4.1 Technology Baseline

| Area | Technology |
|---|---|
| Framework | Next.js |
| Language | TypeScript |
| Rendering | Next.js App Router |
| UI | Reusable component architecture |
| Styling | Consistent design system |
| API communication | HTTP/JSON through Go backend |
| Live updates | Server-Sent Events |
| Validation | Runtime validation for API responses and user inputs |
| Testing | Unit, component, integration, and end-to-end tests |

Specific component libraries, CSS frameworks, form libraries, and client-state libraries are implementation decisions. They must not be introduced without checking the project's existing dependencies and documenting material choices.

### 4.2 Frontend Responsibilities

The frontend owns:

- Page rendering and navigation.
- User interaction and input validation.
- Presentation of incidents, investigations, evidence, hypotheses, and reports.
- Client-side loading, error, and empty states.
- SSE connection management.
- Client-side caching and synchronization.
- Presentation-level filtering, sorting, and pagination.
- Accessible interaction patterns.

The frontend does not own:

- Incident or investigation business rules.
- AI planning or LangGraph execution.
- Root-cause evaluation.
- Evidence normalization.
- Observability provider integration.
- Authoritative investigation status.
- Durable event persistence.
- Model-provider communication.

### 4.3 Backend Communication Boundary

All frontend backend communication must go through the Go public API defined in SPEC-008.

The browser must never:

- Call the Python AI Engine directly.
- Call Loki, Prometheus, Tempo, or Grafana APIs directly.
- Connect directly to PostgreSQL.
- Store AI provider credentials.
- Execute arbitrary SQL, shell commands, or production operations.

The frontend must not assume that the Python AI Engine is publicly accessible.

### 4.4 Suggested Directory Structure

```text
frontend/
├── src/
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   ├── incidents/
│   │   │   ├── page.tsx
│   │   │   ├── new/
│   │   │   └── [incidentId]/
│   │   ├── investigations/
│   │   │   └── [investigationId]/
│   │   ├── services/
│   │   ├── settings/
│   │   └── not-found.tsx
│   ├── components/
│   │   ├── layout/
│   │   ├── common/
│   │   ├── dashboard/
│   │   ├── incidents/
│   │   ├── investigations/
│   │   ├── evidence/
│   │   ├── hypotheses/
│   │   ├── reports/
│   │   └── settings/
│   ├── features/
│   │   ├── incidents/
│   │   ├── investigations/
│   │   ├── evidence/
│   │   ├── reports/
│   │   └── services/
│   ├── hooks/
│   ├── lib/
│   │   ├── api/
│   │   ├── events/
│   │   ├── validation/
│   │   └── utilities/
│   ├── types/
│   └── styles/
├── public/
├── tests/
└── package.json
```

This is a logical organization guideline, not a requirement to create empty folders or unnecessary abstractions.

Feature-specific logic should remain close to the feature that uses it. Shared components should only be extracted when they have genuine reuse.

---

## 5. Application Navigation and Information Architecture

### 5.1 Primary Navigation

The MVP navigation should contain:

1. Dashboard
2. Incidents
3. Services
4. Evaluations
5. Settings

Investigation details are accessed through incidents or direct investigation links.

### 5.2 Navigation Requirements

- The current navigation item must be visually identifiable.
- Navigation must remain consistent across application pages.
- Incident and investigation identifiers must be preserved in route parameters.
- Browser back and forward navigation must work.
- Refreshing a detail page must restore the relevant resource from the backend.
- Unknown routes must display a meaningful not-found page.
- Navigation must not depend on transient in-memory state.

### 5.3 Proposed Route Map

| Route | Purpose |
|---|---|
| `/` | Dashboard |
| `/incidents` | Incident listing |
| `/incidents/new` | Create incident |
| `/incidents/{incidentId}` | Incident details and investigation history |
| `/investigations/{investigationId}` | Investigation workspace |
| `/services` | Service registry |
| `/services/{serviceId}` | Service details |
| `/evaluations` | Synthetic evaluation scenarios and runs |
| `/settings` | Application settings |
| `/settings/integrations` | Observability integration configuration |
| `/settings/models` | AI model provider configuration |

Route parameters must use the identifiers defined by the backend contracts.

The frontend must not invent identifiers or assume that display names are unique.

---

## 6. Screen Specifications

### 6.1 Dashboard

**Objective:** Give engineers an immediate overview of the current operational investigation workload.

Required content:

- Active investigation count.
- Recent incidents.
- Recent investigation activity.
- Investigation status distribution.
- Recently completed or inconclusive investigations.
- Integration/provider health indicators, where supported by backend data.

Interactions:

- Open an incident.
- Navigate to the incident list.
- Create an incident.
- Open an investigation.
- Navigate to integration settings.

Requirements:

- Dashboard metrics must be derived from backend data (`GET /api/v1/metrics` and bounded `GET /api/v1/incidents` / `GET /api/v1/investigations` queries).
- The frontend must not calculate authoritative incident or investigation status.
- Empty installations must show a useful getting-started experience.
- Provider unavailability must be clearly distinguishable from a healthy provider with no data.

Dashboard metrics should not imply operational monitoring capabilities that are not yet implemented.

### 6.2 Incident Listing

**Objective:** Allow engineers to find and manage incidents.

Required information:

- Incident title.
- Severity.
- Status.
- Affected service, where available.
- Creation time.
- Last updated time.
- Investigation status or summary, where available.

Interactions:

- Create an incident.
- Open incident details.
- Filter by severity and status.
- Search by supported incident fields.
- Sort and paginate results.

Requirements:

- Use backend-supported filtering and pagination where available.
- Do not implement fake filters that only appear to work.
- Clearly distinguish an empty result set from an API failure.
- Preserve filters and pagination in URL state when practical.

### 6.3 Incident Creation

**Objective:** Capture the minimum information required to create a meaningful incident.

The form must follow the incident creation contract in SPEC-008.

It should present:

- Incident title.
- Description.
- Severity (`critical`, `high`, `medium`, `low`).
- Affected service selection (`affected_services` is optional; zero-service incidents are permitted per SPEC-003 UC-005).
- Incident UTC `time_window` (`start_time`, `end_time`, with `end_time > start_time`).

Requirements:

- Required fields must be clearly identified.
- Input must be validated before submission.
- Backend validation errors must be displayed in context.
- Duplicate submissions must be prevented or handled using the API's idempotency support.
- Successful creation must navigate to the incident detail page.
- The form must not silently discard entered values after recoverable failures.

Do not add fields that are not supported by the domain and API contracts.

### 6.4 Incident Detail

**Objective:** Provide a consolidated view of one incident.

Required sections:

1. Incident summary.
2. Severity and lifecycle status.
3. Affected services.
4. Relevant timestamps.
5. Investigation history.
6. Latest RCA summary, when available.
7. Available incident actions.

Interactions:

- Edit permitted incident fields.
- Start a new investigation.
- Open an existing investigation.
- Review the latest report.
- Navigate between investigations associated with the incident.

Requirements:

- An incident may have multiple investigations.
- Each investigation must be independently identifiable.
- The frontend must not assume that an incident has only one investigation.
- Lifecycle actions must respect the backend's valid state transitions (`open -> investigating -> resolved -> closed`, plus `resolved -> open` per SPEC-002 §3.2).
- Accepting an RCA report must **not** automatically resolve the parent incident (`BR-001`).
- Incident updates must handle `409` / `412 Precondition Failed` conflicts cleanly, and mutating `POST` actions must supply `Idempotency-Key`.

### 6.5 Investigation Workspace

**Objective:** Provide the primary working environment for observing and reviewing an investigation.

This is the most important screen in the SentinelAI frontend.

Required sections:

**A. Investigation header**

- Investigation identifier or recognizable label.
- Associated incident.
- Current investigation status.
- Start time and relevant timestamps.
- Current stage, when available.
- Available actions based on status.

**B. Progress overview**

- Current workflow stage.
- Completed stages.
- Active investigator tasks.
- Failed or skipped tasks.
- Evidence collection progress.
- Investigation iteration, when exposed by the backend.

**C. Investigation activity timeline**

Display relevant events in chronological order.

Examples include (canonical SPEC-008 v1.1 §11.5 event types):

- `investigation_created` / `investigation_queued`
- `investigation_started`
- `plan_created`
- `investigator_started` / `investigator_completed`
- `evidence_collected`
- `hypothesis_generated` / `hypothesis_evaluated`
- `additional_evidence_required`
- `report_generated` / `review_requested`
- `investigation_resumed` / `investigation_cancelled` / `investigation_failed` / `investigation_completed`

The event types and payloads must follow SPEC-008 v1.1.

**D. Results navigation**

Provide clear navigation to:

- Evidence.
- Hypotheses.
- RCA report.
- Review history, where available.

**E. Investigation controls**

Actions may include:

- Cancel investigation (enabled for `pending`, `queued`, `running`, `paused`).
- Resume investigation (`POST .../resume`, enabled for `paused`, `failed`, or `cancelled` checkpoints).
- Review report (`POST .../review`, enabled for `waiting_for_review`).
- Request further investigation (`needs_more_investigation` via `POST .../review`, bounded by `max_review_cycles = 3`).

Only actions valid for the current investigation state should be enabled.

Requirements:

- The page must load authoritative state through REST.
- SSE must be used for live notifications.
- Reconnecting to the page must not create another investigation.
- Browser disconnection must not cancel backend execution.
- The UI must distinguish a paused investigation from a failed or completed investigation.
- The user must be able to inspect the latest known state even when SSE is unavailable.

### 6.6 Evidence Explorer

**Objective:** Allow engineers to inspect the evidence collected during an investigation.

Evidence must follow SPEC-007.

Required capabilities:

- List evidence associated with an investigation.
- Filter by evidence category or source type where supported.
- Inspect evidence details.
- Display collection timestamps.
- Display source and provenance metadata.
- Display relevant time ranges.
- Navigate between related evidence.
- Identify unavailable or incomplete evidence.

Potential evidence categories include:

- Logs.
- Metrics.
- Traces.
- Deployment events.
- Other normalized evidence types defined by SPEC-007.

Evidence detail views should expose:

- Evidence identifier.
- Evidence type.
- Source provider.
- Associated service, where available.
- Observation time or time range.
- Collection time.
- Relevant source reference.
- Normalized summary.
- Relevant metadata.
- Collection status or limitations.

Requirements:

- Evidence must remain distinguishable from AI-generated interpretations.
- The frontend must not fabricate missing metadata.
- Large raw payloads must not be loaded unnecessarily.
- Truncated content must be explicitly identified.
- Source references must be displayed safely.
- Untrusted telemetry content must be rendered as plain text/data, never executable markup (`dangerouslySetInnerHTML` is prohibited).
- Source references (`raw_ref`) must only be rendered as clickable links if they use `http://` or `https://` schemes.
- Empty evidence and failed evidence retrieval must be presented differently.

### 6.7 Hypothesis Comparison

**Objective:** Help engineers understand and compare possible root causes.

Hypothesis information must follow SPEC-007.

Each hypothesis view should display, where provided by the contract:

- Hypothesis statement.
- Explanation.
- Evaluation status.
- Confidence information and its defined interpretation.
- Supporting evidence references.
- Contradicting evidence references.
- Missing evidence.
- Limitations and uncertainty.

Interactions:

- Open supporting evidence.
- Open contradicting evidence.
- Compare multiple hypotheses.
- Navigate to the final RCA report.

Requirements:

- Do not display an LLM-generated confidence value as a calibrated probability unless the underlying contract and evaluation support that interpretation.
- Do not hide contradicting evidence.
- Do not rank hypotheses solely by a confidence score.
- Distinguish an untested hypothesis from a rejected hypothesis.
- Do not convert missing evidence into negative evidence.

### 6.8 RCA Report Viewer

**Objective:** Present the investigation's final or interim findings in an understandable and verifiable format.

The report must follow SPEC-007.

Required presentation areas, where defined by the report contract:

1. Summary & executive context.
2. Affected services & scope.
3. Incident timeline.
4. Observed facts.
5. Ranked hypotheses (including alternative hypotheses).
6. Supporting evidence references.
7. Contradicting evidence references.
8. Confidence assessment & uncertainty notes.
9. Missing evidence & limitations.
10. Recommended next steps.
11. Outcome (`inconclusive` vs root cause identified) & review status.
12. Report version (`v1`, `v2`, ...), `superseded` indicator, and generation timestamp.

Requirements:

- Every evidence reference must link to its evidence detail.
- The report must clearly identify unsupported or unresolved conclusions.
- Interim, `inconclusive`, and `superseded` historical reports must be visibly distinguishable from the active conclusion.
- The report version must be identifiable.
- Historical report versions must remain accessible (`GET .../reports` and `GET .../reports/{report_id}`).
- Support Markdown export (`GET .../report/markdown` or `Accept: text/markdown` per FR-163).
- Render report text/Markdown safely without raw HTML passthrough.
- The frontend must not modify report content locally and present it as an authoritative backend report.

### 6.9 Human Review and Investigation Feedback

**Objective:** Allow an engineer to formally review the generated RCA report (`POST .../review`) and separately submit non-mutating evaluation feedback (`POST .../feedback`).

The UI must support the review decisions defined in SPEC-008 v1.1 (`POST .../review`, valid in `waiting_for_review`):

- `accepted`
- `rejected`
- `needs_more_investigation` (automatically queues bounded resumption to produce `v+1`)

The review interface should include:

- Current `report_version` and `review_cycles_used / max_review_cycles` (`3`).
- Review decision (`needs_more_investigation` disabled with explanation when `review_cycles_used >= 3`).
- Reviewer comments and `additional_questions` (when requesting more investigation).
- Confirmation before submitting a consequential decision.
- Submission status and resulting investigation state.

Requirements:

- A review must be associated with the active `report_version` (stale version returns `409 Conflict`).
- The UI must prevent accidental repeated submissions (`Idempotency-Key`).
- Backend validation and conflict responses (`409` for exhausted review cycles or stale version) must be handled visibly.
- A stale report must not be silently reviewed as if it were the latest version.
- The UI must refresh authoritative state after review submission.
- Non-mutating evaluation feedback (`POST .../feedback` with `category`, `rating`, `comments` per FR-175) must be a separate action available on completed/inconclusive reports without altering investigation status.

### 6.10 Service Registry

**Objective:** Allow engineers to view and manage services known to SentinelAI.

Required capabilities:

- List registered services.
- View service details.
- Create a service.
- Update supported service metadata.
- Activate and deactivate services (`UC-004`, `FR-037`).
- Display service-to-telemetry mappings where available.
- Display associated incidents and investigations where supported.

The service model and editable fields must follow SPEC-004 and SPEC-008.

Do not create frontend-only service attributes that cannot be persisted by the backend.

### 6.11 Settings and Integrations

**Objective:** Provide a clear interface for configuring the local SentinelAI installation.

Settings should be divided into:

- Observability integrations.
- AI model provider configuration.
- General application settings.

Integration configuration should display:

- Configured provider.
- Connection status, when available.
- Last successful connectivity check, when available.
- Supported capabilities.
- Relevant validation or connection errors.

Model configuration should display:

- Selected model provider.
- Model identifier.
- Connection status.
- Relevant configuration fields.
- Validation results.

Security requirements:

- Secret values must never be returned to the browser unnecessarily.
- Existing secrets must be masked.
- A masked secret must not be interpreted as the actual secret value during updates.
- Secret replacement must be an explicit operation.
- Credentials must not be written to browser logs or local storage.

Only expose configuration operations supported by backend contracts and the security specification.

### 6.12 Synthetic Evaluations (`UC-017`)

**Objective:** Allow engineers to browse built-in synthetic incident scenarios, trigger evaluation runs, and inspect evaluation results.

Required capabilities:

- List synthetic evaluation scenarios (`GET /api/v1/evaluations/scenarios`).
- Trigger evaluation runs for all or selected scenarios (`POST /api/v1/evaluations/runs`).
- List and inspect evaluation run results (`GET /api/v1/evaluations/runs`), including pass/fail status, citation accuracy, and latency/token metrics.
- Distinguish running evaluations from completed or failed runs without blocking other UI navigation.

---

## 7. Investigation Live-Update Architecture

### 7.1 REST and SSE Responsibilities

The frontend must follow SPEC-008.

**REST is authoritative** for:

- Current incident state.
- Current investigation state.
- Evidence.
- Hypotheses.
- RCA reports.
- Review history.

**SSE is used for:**

- Investigation progress notifications.
- Activity timeline updates.
- Stage changes.
- Evidence collection notifications.
- Hypothesis and report generation notifications.
- Lifecycle changes.

An SSE event must not be treated as a complete replacement for fetching authoritative resource state.

### 7.2 SSE Lifecycle

The frontend must:

1. Load investigation state through REST.
2. Establish an SSE connection for the investigation using `fetch`-based SSE with `Authorization` headers or `HttpOnly` session cookies (`SPEC-008 v1.1 §11.9`; native `EventSource` must not be used if custom auth headers are required).
3. Process valid events.
4. Update presentation state without duplicating events.
5. Reconnect after transient connection failures.
6. Use `Last-Event-ID` when supported by the contract.
7. Handle `resync_required` events (`SPEC-008 v1.1 §11.7`) by refreshing authoritative state via REST and resetting `Last-Event-ID`.
8. Close the connection when it is no longer needed.

### 7.3 Event Handling

Requirements:

- Follow event names and payload schemas in SPEC-008.
- Handle duplicate events safely.
- Preserve event ordering using the sequence information defined by the contract.
- Do not assume every event will be received.
- Do not assume event delivery is exactly once.
- Ignore or safely handle unknown event types.
- Validate event payloads before using them.
- Do not allow malformed events to crash the application.
- Refresh REST state when event history is unavailable or inconsistent.

### 7.4 Reconnection and Recovery

The frontend must handle:

| Scenario | Expected behavior |
|---|---|
| Initial connection failure | Display live updates unavailable; retain REST state |
| Temporary network interruption | Attempt bounded reconnection |
| Duplicate event | Avoid duplicate timeline entries or state transitions |
| Missing event sequence | Reconcile using REST |
| Event history unavailable (`resync_required`) | Fetch current state via REST, reset `Last-Event-ID`, and continue |
| Browser refresh | Restore state and reconnect |
| User navigates away | Release the unused connection |
| Investigation completes | Display terminal state and close stream when appropriate |
| Browser disconnects | Do not cancel backend investigation |

The reconnection strategy must avoid aggressive retry loops.

### 7.5 State Synchronization

The frontend should distinguish:

- Server-confirmed state.
- Pending local user actions.
- Transient presentation state.
- Live event notifications.

A live event may trigger a resource refresh rather than directly mutating complex domain state.

REST remains the source of truth.

---

## 8. Client State and Data Management

### 8.1 State Categories

The frontend should separate state into:

1. **Server state:** Incidents, services, investigations, evidence, hypotheses, reports.
2. **UI state:** Open panels, selected tabs, filters, sorting, modal visibility.
3. **Form state:** User input and validation.
4. **Connection state:** SSE connectivity and synchronization status.

### 8.2 State Management Requirements

- Avoid duplicating authoritative server state across unrelated components.
- Use a consistent API client.
- Centralize error handling.
- Support request cancellation when a page or component no longer needs a request.
- Prevent stale responses from overwriting newer data.
- Apply cache invalidation or refetching after mutations.
- Keep UI-only state separate from backend entities.
- Avoid introducing a global state library unless justified.

### 8.3 Runtime Validation

TypeScript types alone do not validate network responses.

The frontend should validate critical external data at runtime, particularly:

- API response envelopes.
- Investigation status values.
- SSE event envelopes.
- Evidence references.
- Hypothesis and RCA report structures.

Generated types from `contracts/openapi/` and `contracts/schemas/` (`SPEC-007 v1.1` `snake_case` JSON contracts) should be preferred where practical.

Do not independently redefine the backend's authoritative data contracts.

---

## 9. Loading, Empty, Error, and Partial States

Every major screen must define the following states:

| State | Expected UI behavior |
|---|---|
| Initial loading | Display a clear loading indicator or skeleton |
| Empty | Explain why no data is available and provide a relevant next action |
| API failure | Show a useful error and retry option where appropriate |
| Unauthorized | Follow the authentication behavior defined in SPEC-011 |
| Not found | Display a resource-specific not-found state |
| Partial data | Show available information and identify missing sources |
| Provider unavailable | Clearly identify the unavailable provider |
| Stale data | Display when data may no longer be current |
| Offline | Preserve useful existing screen state and indicate connectivity loss |
| Mutation pending | Prevent accidental duplicate actions and indicate progress |

### 9.1 Partial-Result Semantics

Partial results are especially important for SentinelAI.

Examples:

- Logs retrieved successfully, metrics unavailable.
- Metrics available, traces unavailable.
- Evidence collected from only some configured providers.
- Investigation completed with insufficient evidence.
- Hypothesis generated but not adequately evaluated.

The UI must distinguish:

- No matching evidence found.
- Evidence source returned an empty result.
- Evidence source failed.
- Evidence source was unavailable.
- Evidence was not requested.
- Evidence collection was incomplete.

These conditions must follow the backend response contracts.

---

## 10. Visual Design System

### 10.1 Design Direction

SentinelAI should have a professional, focused engineering interface.

The visual language should prioritize:

- Readability.
- Information density without clutter.
- Clear hierarchy.
- Consistent spacing.
- Strong contrast.
- Predictable navigation.
- Clear status communication.

The UI should feel like a practical engineering tool rather than a generic chatbot.

### 10.2 Shared Components

Create reusable components where appropriate:

- Application shell.
- Navigation sidebar.
- Page header.
- Status indicator.
- Severity indicator.
- Data table.
- Filter controls.
- Search field.
- Pagination.
- Timeline.
- Evidence card.
- Evidence detail panel.
- Hypothesis card.
- Report section.
- Loading skeleton.
- Empty state.
- Error state.
- Confirmation dialog.
- Toast or notification.
- Copyable identifier/reference.

### 10.3 Status and Severity Presentation

Status and severity must use consistent labels and visual treatment.

Requirements:

- Color must not be the only way to communicate status.
- Include text labels or accessible equivalents.
- Do not invent new backend status values.
- Use the mappings defined by SPEC-002 and SPEC-008.
- Distinguish investigation lifecycle status from incident lifecycle status.
- Distinguish provider health from investigation status.

### 10.4 Design Tokens

Define shared tokens for:

- Colors.
- Typography.
- Spacing.
- Borders.
- Radius.
- Shadows.
- Focus states.
- Layering.
- Animation durations.

Avoid scattered hard-coded values across components.

Specific color palettes and themes should be selected during implementation planning and documented consistently.

### 10.5 Dark and Light Themes

The frontend should support a coherent primary theme.

Dark and light theme support may be included if it can be implemented without delaying essential MVP functionality.

Theme preference must not be stored in a way that exposes sensitive information.

---

## 11. Responsive Behavior

The application is primarily intended for desktop engineering workflows.

Requirements:

- Desktop must receive the primary layout and information density.
- Tablet layouts should remain usable.
- Narrow screens must avoid horizontal overflow for normal application navigation.
- Tables should adapt through responsive columns, horizontal scrolling, or detail views.
- Critical incident and investigation actions must remain accessible.
- Modals and forms must remain usable at smaller viewport sizes.

Responsive support must not result in the removal of essential investigation information.

---

## 12. Accessibility

Target **WCAG 2.2 Level AA** for core application workflows.

Requirements:

- Semantic HTML.
- Keyboard-accessible navigation and controls.
- Visible focus indicators.
- Appropriate labels for inputs.
- Accessible validation messages.
- Sufficient text and interface contrast.
- Screen-reader-friendly status updates.
- Accessible dialogs and menus.
- No interaction that depends solely on color.
- Respect reduced-motion preferences.
- Meaningful headings and page structure.

Live investigation updates must not overwhelm assistive technology with unnecessary announcements. Use appropriate announcement priority for important state changes.

---

## 13. Frontend Security

The frontend must comply with SPEC-005 and SPEC-011.

Requirements:

- No secrets embedded in frontend bundles.
- No AI model credentials exposed to browser code.
- No direct access to internal Python APIs.
- No direct database access.
- No unsafe HTML rendering of telemetry or AI-generated content (`dangerouslySetInnerHTML` and raw HTML Markdown passthrough are prohibited).
- Validate and safely render untrusted text; restrict clickable `raw_ref` / provenance links to `http://` and `https://` schemes.
- Avoid exposing internal infrastructure details unnecessarily.
- Handle authentication and session behavior according to SPEC-011.
- Avoid logging sensitive request or response content.
- Do not store credentials in local storage or session storage.

All backend authorization decisions must remain server-side.

The frontend must never be treated as a security boundary.

---

## 14. Error Handling and Notifications

The frontend must provide a consistent error presentation strategy.

### 14.1 Error Categories

- Validation errors.
- Network errors.
- Backend errors.
- Conflict errors.
- Provider errors.
- Investigation execution errors.
- SSE connection errors.
- Authentication errors.
- Unexpected application errors.

### 14.2 Error Presentation

Errors should explain:

1. What operation failed.
2. Whether the current data remains available.
3. Whether retrying is safe.
4. What action the user can take.

Do not expose stack traces, secrets, or internal infrastructure credentials.

Use the API error envelope defined by SPEC-008.

### 14.3 Notifications

Notifications should be reserved for meaningful events:

- Incident successfully created.
- Investigation started.
- Investigation completed.
- Investigation failed.
- Review successfully submitted.
- Configuration validation failed.

Routine progress events should normally appear in the investigation timeline rather than producing repeated toast notifications.

---

## 15. Performance Requirements

The frontend should remain responsive while displaying active investigation updates.

Requirements:

- Avoid unnecessary full-page refreshes.
- Avoid excessive API polling.
- Use SSE for investigation progress.
- Paginate large collections.
- Avoid loading all evidence payloads at once.
- Lazy-load expensive detail views when appropriate.
- Prevent unnecessary component re-rendering.
- Avoid rendering unbounded event histories.
- Use appropriate loading feedback for slow backend operations.

Performance targets should be established through a documented baseline using the agreed local development environment.

The frontend must not claim that an investigation is complete merely because a request or connection has ended.

---

## 16. Testing Strategy

### 16.1 Unit Tests

Test:

- API client behavior.
- Response validation.
- Status mappings.
- Date/time formatting.
- Event parsing.
- Duplicate event handling.
- Error classification.
- Client-side utilities.

### 16.2 Component Tests

Test:

- Incident cards and tables.
- Investigation status indicators.
- Evidence presentation.
- Hypothesis comparison.
- RCA report sections.
- Forms and validation.
- Loading, empty, error, and partial states.

### 16.3 Integration Tests

Test:

- Incident creation and retrieval.
- Investigation creation and retrieval.
- Investigation page loading.
- Evidence and hypothesis retrieval.
- RCA report retrieval.
- Human review submission.
- SSE connection and reconnection.
- REST reconciliation after event gaps.

### 16.4 End-to-End Tests

At minimum, automate these user journeys:

1. Open the dashboard.
2. Create an incident.
3. Start an investigation.
4. Observe progress.
5. Inspect evidence.
6. Compare hypotheses.
7. Open the RCA report.
8. Submit a review.
9. Verify the updated investigation state.

Also test:

- API unavailable.
- SSE unavailable.
- Duplicate events.
- Browser refresh during investigation.
- Partial observability provider failure.
- Inconclusive investigation.
- Invalid or stale review submission.

### 16.5 Accessibility and Visual Tests

- Validate keyboard navigation.
- Check accessible labels and focus behavior.
- Test important screens at desktop and smaller viewport sizes.
- Add visual regression tests for stable, high-value screens where practical.

Tests must not rely exclusively on mocked happy paths. At least one end-to-end journey should use the integrated local environment.

---

## 17. Frontend Observability

The frontend should provide enough diagnostic information to troubleshoot application failures without leaking sensitive data.

Capture, where practical:

- API request failures.
- Request duration.
- SSE connection and reconnection outcomes.
- Client-side exceptions.
- Failed form submissions.
- Unexpected event payloads.
- Application version.

Requirements:

- Correlation and request identifiers should be retained when supplied by the backend.
- Do not log secrets or full sensitive telemetry payloads.
- Avoid collecting unnecessary user or environment information.
- Frontend telemetry must not become a dependency for core application functionality.

Detailed application observability is covered by SPEC-014.

---

## 18. MVP Scope and Exclusions

### 18.1 MVP Frontend Scope

The MVP must include:

- Application shell and navigation.
- Dashboard.
- Incident listing.
- Incident creation and details.
- Service listing, details, and activation controls.
- Investigation workspace.
- Live investigation progress.
- Evidence explorer.
- Hypothesis comparison.
- RCA report viewer and Markdown export.
- Human review and feedback workflows.
- Synthetic evaluations (`UC-017`).
- Basic integration and model settings.
- Loading, error, empty, and partial-result states.
- Responsive desktop-first layout.
- Core accessibility requirements.

### 18.2 Out of Scope

Unless explicitly approved through a specification change:

- Multi-tenant organization management.
- Complex enterprise RBAC administration.
- Native mobile applications.
- Real-time collaborative editing.
- Chat-based autonomous incident management.
- Production remediation controls.
- Advanced analytics dashboards.
- Custom dashboard builders.
- Drag-and-drop workflow editors.
- Complex visual query builders.
- Arbitrary log query interfaces that bypass the backend evidence API.

---

## 19. Frontend Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| UI-AC-001 | Frontend uses the approved Next.js and TypeScript architecture | Architecture review |
| UI-AC-002 | Frontend communicates through the Go public API | Integration test |
| UI-AC-003 | Frontend does not access Python APIs directly | Architecture review |
| UI-AC-004 | Frontend does not access observability providers directly | Architecture review |
| UI-AC-005 | Primary navigation and route structure are implemented | E2E test |
| UI-AC-006 | Dashboard displays backend-derived operational information | Integration test |
| UI-AC-007 | Incident listing supports backend-backed pagination and filtering | Integration test |
| UI-AC-008 | Incident creation follows the API contract | E2E test |
| UI-AC-009 | Incident details display associated investigations | Integration test |
| UI-AC-010 | Investigation workspace displays authoritative status | Integration test |
| UI-AC-011 | Investigation progress is displayed using SSE | Integration test |
| UI-AC-012 | SSE disconnection does not cancel an investigation | E2E test |
| UI-AC-013 | SSE reconnection handles duplicate events safely | Integration test |
| UI-AC-014 | Missing event history triggers REST reconciliation | Integration test |
| UI-AC-015 | Evidence explorer displays provenance and source metadata | Component and integration tests |
| UI-AC-016 | Evidence retrieval failures are distinguishable from empty results | Component test |
| UI-AC-017 | Hypotheses display supporting and contradicting evidence | Integration test |
| UI-AC-018 | Hypothesis uncertainty is not presented as calibrated probability without evidence | UX and contract review |
| UI-AC-019 | RCA reports display traceable evidence references | E2E test |
| UI-AC-020 | Historical report versions are accessible when supported by the API | Integration test |
| UI-AC-021 | Human review supports valid review actions | E2E test |
| UI-AC-022 | Stale report review conflicts are handled visibly | Integration test |
| UI-AC-023 | Service registry supports required MVP operations | E2E test |
| UI-AC-024 | Integration and model settings do not expose stored secrets | Security test |
| UI-AC-025 | Loading, empty, error, and partial states exist for primary screens | Component tests |
| UI-AC-026 | UI handles API failures without losing useful existing state | Integration test |
| UI-AC-027 | Critical workflows pass WCAG 2.2 AA automated accessibility checks and keyboard tab-order navigation | Accessibility test |
| UI-AC-028 | Core layouts render with zero horizontal overflow at `1280x800` desktop and `768x1024` tablet viewports | Responsive test |
| UI-AC-029 | Evidence explorer paginates with `limit <= 100` and does not eagerly fetch unbounded raw payloads | Performance test |
| UI-AC-030 | Frontend logs do not expose credentials or sensitive telemetry | Security review |
| UI-AC-031 | Core end-to-end incident investigation journey passes | E2E test |
| UI-AC-032 | Frontend remains usable when SSE is unavailable | E2E test |
| UI-AC-033 | Synthetic evaluation scenarios and runs (`UC-017`) can be listed, triggered, and inspected via `/evaluations` | E2E test |
| UI-AC-034 | RCA reports can be exported as Markdown (`FR-163`) and historical `superseded` versions remain distinguishable | Integration test |
| UI-AC-035 | SSE `resync_required` triggers REST reconciliation and `Idempotency-Key` prevents duplicate `POST` mutations | Integration test |
| UI-AC-036 | Human review separates `POST .../review` (`max_review_cycles = 3` `409` handling) from `POST .../feedback` | Integration test |
| UI-AC-037 | Unauthenticated/unauthorized (`401`/`403`) REST and SSE responses are handled cleanly without credential leakage | Security test |

---

## 20. Requirement Traceability

Every UI requirement must be traceable to:

- Its originating product or system requirement.
- The relevant API or data contract.
- The frontend screen or component.
- An implementation task.
- A verification method.

Maintain a requirement traceability matrix in the project documentation.

No frontend feature should introduce a new backend business rule without updating the appropriate source specification.

---

## 21. Open Decisions

The following decisions should be resolved during review or implementation planning:

| ID | Decision | Guidance |
|---|---|---|
| UI-OD-001 | Component library | Evaluate against accessibility, maintenance, and project complexity |
| UI-OD-002 | Styling approach | Select one consistent approach; avoid mixing competing systems |
| UI-OD-003 | Client-state library | Prefer framework capabilities unless complexity justifies another dependency |
| UI-OD-004 | Form library | Select based on validation and form complexity |
| UI-OD-005 | Runtime schema validation | Prefer generation or reuse from API contracts |
| UI-OD-006 | Theme support | Prioritize one polished theme; add a second if low-cost |
| UI-OD-007 | Frontend error monitoring | Decide during SPEC-014 implementation planning |
| UI-OD-008 | Visual regression tooling | Select based on the final test environment |
| UI-OD-009 | SSE event retention UX | Follow retention and replay behavior defined by SPEC-008 and SPEC-013 |
| UI-OD-010 | API base URL and deployment routing | Define consistently for local and containerized environments |

Unresolved decisions must not block the creation of the specification unless they prevent a required workflow from being defined.

Material technology decisions must be recorded as ADRs.

---

## 22. Dependencies on Subsequent Specifications

- SPEC-010: Observability integration details.
- SPEC-011: Security, authentication, and authorization.
- SPEC-012: Testing and evaluation strategy.
- SPEC-013: Deployment and operational architecture.
- SPEC-014: Application observability.

SPEC-009 defines frontend behavior but does not override these specifications.

---

## 23. Change Management

Any change affecting:

- User workflows.
- Navigation.
- API interactions.
- Event handling.
- Evidence presentation.
- Hypothesis interpretation.
- RCA review behavior.
- Security boundaries.
- Accessibility requirements.

must be reflected in this document and reviewed against dependent specifications.

Approved specifications must not be silently rewritten by implementation tasks.

---

## 24. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-08 | Initial UI/UX and frontend architecture specification |
| 1.1 | 2026-12-08 | Resolved SPEC-009-review.md findings: added `UC-017` `/evaluations` screen & `UI-AC-033`, aligned canonical `SPEC-008 v1.1` SSE event names + `resync_required` + `fetch`-SSE auth, separated `POST .../review` vs `POST .../feedback`, added `max_review_cycles = 3` & `/resume` distinction, added `FR-163` Markdown export & 12-section `RCAReport` alignment, added service activate/deactivate & `BR-001` incident lifecycle guardrails, prohibited `dangerouslySetInnerHTML`, and quantified `UI-AC-027`–`UI-AC-029` + `UI-AC-034`–`UI-AC-037` |

**End of SPEC-009**