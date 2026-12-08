# SPEC-008 Architecture & Contract Review: API and Event Contracts

| Field | Value |
|---|---|
| Document Reviewed | `specs/spec8.md` (SPEC-008 v1.0 — Target path: `docs/03-api/api-and-event-contracts.md`) |
| Review Date | 2026-12-08 |
| Reviewer | SentinelAI Architecture Review |
| Overall Assessment | **Blocked** |
| Approval Recommendation | **Do Not Approve** — Resolve Critical contract, ownership, and missing-endpoint blockers before implementation |

> **Repository Path & Prerequisite Note**:
> - `AGENTS.md` and `SPECIFICATION_STATUS.md` are **not present** in the repository.
> - `docs/03-api/api-and-event-contracts.md` does **not exist** at that path; all specifications reside at `specs/spec1.md` through `specs/spec8.md`. This review evaluates `specs/spec8.md` against `specs/spec1.md`–`specs/spec7.md`.

---

## 1. Executive Summary

`SPEC-008` establishes a clear high-level API architecture: Go serves as the sole public `/api/v1` gateway and SSE server, Python operates as an internal `/internal/v1` AI Engine, REST remains authoritative over SSE, and OpenAPI 3.1.x + JSON Schema Draft 2020-12 are mandated as machine-readable contracts.

However, `SPEC-008` cannot be approved for implementation in its current form due to **four Critical blockers** and **seven Major gaps**:

1. **Broken Go Facade Contract (`CRIT-001`)**: `§3.3` and `§7.8` require Go to act as a facade over Python-owned AI data (evidence, hypotheses, RCA reports, reviews) via Python internal read APIs, yet `§8.2` omits all Python internal read/review/replay endpoints.
2. **Wire-Format Incompatibility with SPEC-007 (`CRIT-002`)**: `SPEC-008` uses `camelCase` across nearly all JSON examples (`requestId`, `investigationId`, `reportVersion`, etc.), directly contradicting `SPEC-007 v1.1 §4.1`, which mandates `snake_case` across all JSON contracts.
3. **Inverted Internal Event Endpoint (`CRIT-003`)**: `§8.2` lists `POST /internal/v1/events` under Go-to-Python APIs, contradicting `§9.2`/`§9.6` (`POST /internal/v1/investigations/{investigationId}/events` under Python-to-Go) and `SPEC-005 §8.2`.
4. **Missing P0 Endpoints (`CRIT-004`)**: Public/internal APIs for Grafana LGTM provider configuration/connectivity (`UC-002`), AI model provider configuration/connectivity (`UC-003`), synthetic evaluations (`UC-017`), audit trails (`FR-176`), and RCA Markdown export (`FR-163`) are absent.
5. **Unresolved Service Boundary Conflict (`MAJ-005`)**: `SPEC-008 §3.2`/`§9.2` places Grafana LGTM queries behind Go, whereas `SPEC-005 ADR-001` places LGTM adapters inside Python (`src/providers/`).

---

## 2. Overall Assessment

**Assessment: `Blocked`**

Implementation must not begin against `SPEC-008 v1.0` until the Critical naming (`snake_case` vs `camelCase`), missing internal facade endpoints, inverted event ingestion route, missing P0 endpoints, and `SPEC-005` observability gateway ownership conflict are explicitly resolved.

---

## 3. Cross-Specification Consistency

| Parent Spec | Alignment Status | Key Consistency Findings |
|---|---|---|
| **SPEC-001 (Vision & Scope)** | Partially Aligned | Preserves read-only observability, no autonomous remediation, and OpenAPI/JSON Schema standards (`§10.2`). |
| **SPEC-002 (SRS)** | Gaps Found | Missing endpoints for `FR-004` (version info), `FR-040`–`FR-048` (LGTM config/test), `FR-140`–`FR-147` (model provider config/test), `FR-163` (Markdown export), `FR-176` (audit retrieval). `§11.5` event names diverge from `SPEC-002 §11.2`. |
| **SPEC-003 (Use Cases)** | Gaps Found | `UC-002`, `UC-003`, `UC-017` lack API endpoints; `UC-005` permits zero-service incidents and `time_window`, whereas `§7.1`/`§7.3` examples require `serviceIds` and `startedAt`. |
| **SPEC-004 (Domain Model)** | Partially Aligned | Respects `sentinel_app` vs `sentinel_ai` schema split and outbox (`§4.5a`), but Go facade cannot read `sentinel_ai` without missing `§8.2` endpoints. `§9.6` vs `SPEC-004 §4.14` conflicts on who persists `investigation_events`. |
| **SPEC-005 (System Architecture)** | **Conflict** | `SPEC-005 ADR-001` places LGTM adapters in Python; `SPEC-008 §3.2`/`§9.2` places them in Go. `SPEC-005 §8.2` defines Python read/replay/eval endpoints omitted from `SPEC-008 §8.2`. `SPEC-005 ADR-002` (`X-Internal-Token`) is omitted from `§4.6`/`§14.2`. |
| **SPEC-006 (Investigation Workflow)** | Gaps Found | `§7.6` omits `max_review_cycles` (`3`) `409` enforcement (`SPEC-006 §13.3`) and leaves `/review` vs `/resume` triggering ambiguous. Event names in `§11.5` diverge from `SPEC-006 §21.1`. |
| **SPEC-007 (Data Contracts)** | **Conflict** | `SPEC-008` uses `camelCase` JSON keys everywhere, violating `SPEC-007 v1.1 §4.1` (`snake_case`). `§7.6` uses `request_more_investigation` vs `needs_more_investigation`. `§18` `contracts/events/` layout diverges from `SPEC-007 §17` `contracts/schemas/`. |

---

## 4. Critical Findings

### CRIT-001: Missing Python Internal Read, Review, and Replay APIs Required by Go Facade
- **Severity**: Critical
- **Affected section**: `§3.3` (API ownership), `§7.8` (API response ownership), `§8.2` (Internal Go-to-Python APIs)
- **Explanation**: `§3.3` designates Go as a facade for public evidence, hypothesis, RCA, and review APIs, and `§7.8` mandates that Go obtain AI-owned resources through authorized internal interfaces rather than querying Python-owned PostgreSQL tables directly. However, `§8.2` defines only `POST /internal/v1/investigations`, `GET /internal/v1/investigations/{investigationId}`, `POST .../resume`, `POST .../cancel`, `POST /internal/v1/events`, and health/ready. There are no Python internal endpoints for reading evidence, hypotheses, RCA reports/versions, SSE replay events (`sequence > Last-Event-ID`), or submitting human reviews and feedback.
- **Impact**: Implementers cannot build the Go public facade endpoints in `§7.3`, `§7.6`, `§7.7`, or `§11.7` without either inventing undocumented internal routes or breaking `SPEC-004`/`SPEC-005` database schema isolation.
- **Recommended correction**: Add explicit Go-to-Python internal endpoints in `§8.2` and `§8.x`:
  - `GET /internal/v1/investigations/{investigation_id}/evidence`
  - `GET /internal/v1/investigations/{investigation_id}/hypotheses`
  - `GET /internal/v1/investigations/{investigation_id}/report`, `/reports`, `/reports/{report_id}`
  - `GET /internal/v1/investigations/{investigation_id}/events` (with `since_seq` query parameter for `Last-Event-ID` replay)
  - `POST /internal/v1/investigations/{investigation_id}/review` and `/feedback`

### CRIT-002: JSON Field Naming Contradicts SPEC-007 v1.1 (`camelCase` vs `snake_case`)
- **Severity**: Critical
- **Affected section**: `§5.1`, `§5.2`, `§6.1`, `§6.2`, `§7.1`, `§7.3`, `§7.4`, `§7.6`, `§7.7`, `§8.3`, `§9.5`, `§11.3`, `§11.4`
- **Explanation**: `SPEC-007 v1.1 §4.1` mandates `snake_case` for all JSON property names (`evidence_id`, `investigation_id`, `incident_id`, `report_id`, `report_version`, `schema_version`, `request_id`, `correlation_id`). `SPEC-008` uses `camelCase` across nearly every request, response, and event example (`requestId`, `correlationId`, `nextCursor`, `hasMore`, `startedAt`, `serviceIds`, `timeRange`, `investigationId`, `incidentId`, `reportId`, `reportVersion`, `eventId`, `eventVersion`, `executionLimits`, `returnedItemCount`).
- **Impact**: Pydantic v2 models enforcing `extra="forbid"` (`SPEC-007`) and Go structs serialized with `snake_case` tags will reject or fail to round-trip `SPEC-008` payloads, breaking `API-AC-010`.
- **Recommended correction**: Convert all JSON property names in `SPEC-008` to `snake_case` to align with `SPEC-007 v1.1 §4.1` (and align path parameter naming consistently across all OpenAPI specs).

### CRIT-003: Misplaced `POST /internal/v1/events` Under Go-to-Python APIs
- **Severity**: Critical
- **Affected section**: `§8.2` vs `§9.2`, `§9.6`
- **Explanation**: `§8.2` (Internal Go-to-Python APIs) includes `POST /internal/v1/events` with purpose *"Receive AI progress events"*, while `§9.2` and `§9.6` (Internal Python-to-Go APIs) define `POST /internal/v1/investigations/{investigationId}/events` for Python to push progress events to Go. Go never pushes AI progress events to Python (`SPEC-005 §8.2`).
- **Impact**: Contradictory internal contract direction and duplicate/unused route definitions between Go and Python.
- **Recommended correction**: Remove `POST /internal/v1/events` from `§8.2` and standardize on `POST /internal/v1/investigations/{investigation_id}/events` under `§9.2`/`§9.6` (Python-to-Go).

### CRIT-004: Missing Public and Internal Contracts for Mandatory P0 Capabilities
- **Severity**: Critical
- **Affected section**: `§7`, `§8`, `§9`
- **Explanation**: Several P0 requirements from `SPEC-002`, `SPEC-003`, and `SPEC-005` lack any endpoint contracts in `SPEC-008`:
  1. Observability provider configuration & connectivity testing (`UC-002`, `FR-040`–`FR-048`).
  2. AI model provider configuration & connectivity testing (`UC-003`, `FR-140`–`FR-147`).
  3. Synthetic evaluation scenario listing, execution, and results (`UC-017`, `SPEC-005 §8.2`).
  4. Audit event query endpoints (`FR-176`, `SPEC-004 §4.13`, `SPEC-005 §8.2`).
  5. RCA report Markdown export (`FR-163`: e.g., `GET /api/v1/investigations/{investigation_id}/report/markdown` or content negotiation).
- **Impact**: Core MVP user journeys (`UC-002`, `UC-003`, `UC-017`) cannot be implemented against `SPEC-008` without unreviewed ad-hoc endpoints.
- **Recommended correction**: Add endpoint contracts for provider/model configuration and connectivity checks, synthetic evaluations, audit events, and Markdown report export (or explicitly document which spec owns their HTTP contracts if deferred).

---

## 5. Major Findings

### MAJ-001: SSE Event Type List and Schema Paths Diverge from SPEC-002, SPEC-006, and SPEC-007
- **Severity**: Major
- **Affected section**: `§11.5`, `§18`
- **Explanation**: `§11.5` renames canonical events from `SPEC-002 §11.2` / `SPEC-006 §21.1` (e.g., `investigator_task_started` vs `investigator_started`, `hypotheses_generated` vs `hypothesis_generated`, `additional_evidence_requested` vs `additional_evidence_required`, `review_required` vs `review_requested`) and omits `investigation_created`. Additionally, `§18` places event schemas under `contracts/events/` with filenames (`investigator-task.schema.json`, `hypothesis-updated.schema.json`) that do not match `§11.5` or `SPEC-007 §17` (`contracts/schemas/`).
- **Impact**: Schema validation and frontend/backend event consumers will fail on mismatched event names and paths.
- **Recommended correction**: Align `§11.5` with the canonical event names in `SPEC-002 §11.2` (explicitly documenting any intentional additions) and align `§18` schema filenames and `contracts/` layout with `SPEC-007 §17`.

### MAJ-002: Human Review Decision Enum and Review-to-Resume Workflow Ambiguity
- **Severity**: Major
- **Affected section**: `§7.4`, `§7.6`
- **Explanation**: `§7.6` uses `"decision": "request_more_investigation"`, whereas `SPEC-004 §4.10` and `SPEC-007 §13.2` use `needs_more_investigation`. Furthermore, `§7.6` does not clarify whether submitting `request_more_investigation` / `needs_more_investigation` automatically resumes the investigation (per `SPEC-006 §15.2`) or requires a separate `POST /api/v1/investigations/{investigation_id}/resume` call (`§7.4` example references `"reviewId"`). `§7.6` also omits the `409 Conflict` behavior when `review_cycles_used >= max_review_cycles` (`3` per `SPEC-006 §13.3`).
- **Impact**: Risk of double-resumption or permanently stalled investigations in `waiting_for_review`.
- **Recommended correction**: Standardize the decision enum (`needs_more_investigation` vs `request_more_investigation`), explicitly define whether `/review` auto-dispatches resumption or transitions to a resumable state for `/resume`, and specify `409 Conflict` when `max_review_cycles` is reached.

### MAJ-003: Unresolved Observability Gateway Ownership (`SPEC-005 ADR-001` vs `SPEC-008 §9.2`) and Missing Query Contracts
- **Severity**: Major
- **Affected section**: `§3.2`, `§3.3`, `§9.2`, `§9.5`
- **Explanation**: `SPEC-008 §3.2` and `§9.2` route all Grafana LGTM queries through Go (`/internal/v1/evidence/{logs,metrics,traces,deployments}/query`), whereas `SPEC-005 ADR-001` places the LGTM read-only adapters inside Python (`src/providers/`). Additionally, `§9.5` provides only a log query example and omits request/response schemas for metrics, traces, deployments, and `ProviderError` payloads.
- **Impact**: Architectural contradiction between `SPEC-005` and `SPEC-008` over which service owns LGTM client code, timeouts, and redaction.
- **Recommended correction**: Explicitly resolve `SPEC-005 ADR-001` vs `SPEC-008 §9.2` via an ADR. If Go owns the LGTM gateway, update `SPEC-005` and define full request/response schemas in `SPEC-008 §9.5` for metrics, traces, deployments, and `ProviderError`.

### MAJ-004: Dispatch Retry Bounds, Conflict Codes, and Payload Mismatch
- **Severity**: Major
- **Affected section**: `§7.3`, `§8.3`, `§10.1`–`§10.4`
- **Explanation**:
  - `§10.2` requires Python to reject conflicting duplicate dispatches without specifying `409 Conflict` vs idempotent `202 Accepted` for identical retries.
  - `§10.4` omits deadline-expiration reconciliation (what happens to an investigation stuck in `queued` if Python remains unreachable past `max_duration_seconds` / dispatch deadline).
  - `§8.3` includes `modelConfigurationReference` and `executionLimits` without matching fields in `§7.3` or `SPEC-007` (`time_window`, `affected_services`).
- **Impact**: Outbox workers may misclassify conflict vs retryable errors or leave investigations permanently `queued`.
- **Recommended correction**: Specify `202` (idempotent ack) vs `409` (conflicting payload), define outbox deadline-expiration reconciliation to `failed`, and align dispatch payloads with `SPEC-007`.

### MAJ-005: SSE Event Persistence Split-Brain and Undefined Resynchronization Event
- **Severity**: Major
- **Affected section**: `§9.6`, `§11.3`, `§11.4`, `§11.7`, `§11.10`, `§23` (`API-OD-005`, `API-OD-010`)
- **Explanation**: `§9.6` implies Go persists progress events before SSE delivery, whereas `SPEC-004 §4.14` and `SPEC-005 §12.2` assign `investigation_events` persistence (with monotonic `sequence_id`) to Python, with Go querying Python on `Last-Event-ID` reconnect (`SPEC-005 §12.4`). Furthermore, `§11.7` requires a *"documented resynchronization notification"* when event history expires, without defining its event name or JSON schema.
- **Impact**: Potential split-brain sequence numbering (`id:` vs `sequence`) and unimplementable client resynchronization.
- **Recommended correction**: Designate a single authoritative event store (Python `sentinel_ai.investigation_events` per `SPEC-004`/`SPEC-005`), mandate `id` equals integer `sequence`, and define the `resync_required` SSE event schema.

### MAJ-006: Missing Concrete Request/Timeout Limits, Internal Auth Header, and Browser SSE Auth Strategy
- **Severity**: Major
- **Affected section**: `§4.6`, `§11.9`, `§14.1`–`§14.5`, `§23` (`API-OD-008`)
- **Explanation**:
  - `§14.2` and `§23` (`API-OD-008`) leave internal authentication unspecified and `§4.6` omits `X-Internal-Token` (defined in `SPEC-005 ADR-002`).
  - `§14.4` requires request body, query param, concurrency, duration, and rate limits without stating concrete default values.
  - `§11.9` requires authorization on SSE reconnect, but native browser `EventSource` cannot attach custom `Authorization` headers; `SPEC-008` does not specify whether clients use `fetch`-based SSE or `HttpOnly` cookies.
- **Impact**: Security limits (`API-AC-020`) are untestable without numeric bounds, and SSE auth may fail in `SPEC-009`.
- **Recommended correction**: Reference `X-Internal-Token` for MVP internal auth, define concrete default limits (e.g., max JSON body 1 MiB, SSE idle timeout, internal HTTP timeouts), and specify browser-compatible SSE auth.

### MAJ-007: Non-Quantitative Acceptance Criteria and Missing Security/Concurrency Tests
- **Severity**: Major
- **Affected section**: `§19`, `§20` (`API-AC-001`–`API-AC-027`)
- **Explanation**: Several acceptance criteria (`API-AC-020`, `API-AC-021`, `API-AC-026`) lack measurable thresholds or status codes. `§19` and `§20` also omit tests for `Idempotency-Key` payload mismatch (`409`/`422`), `ETag`/`If-Match` stale write (`412`), `413`/`415` enforcement, SSE unauthorized reconnect (`401`/`403`), and stale `report_version` review rejection.
- **Impact**: Acceptance criteria cannot be verified objectively in CI.
- **Recommended correction**: Add concrete thresholds/status codes to `API-AC-*` and add the missing security, idempotency-conflict, and concurrency test cases to `§19`.

---

## 6. Minor Findings

- **MIN-001 (`§7.1` Incident Payload Mismatch)**: `POST /api/v1/incidents` example uses `"startedAt"`, `"serviceIds"`, and `"environment"`, whereas `SPEC-002 FR-014`, `SPEC-004`, and `SPEC-007` use `time_window` (`start_time`, `end_time`) and `affected_services` (permitting empty list), with `environment` belonging to `Service`.
- **MIN-002 (`§6.3`, `§13.3` Missing `412`/`428` Status Codes)**: `§13.3` recommends `ETag`/`If-Match` optimistic concurrency, but `§6.3` omits `412 Precondition Failed` (and `428 Precondition Required`).
- **MIN-003 (`§12.4` Sorting Grammar Undefined)**: `§7.1` includes `sort` query param and `§12.4` requires an allowlist, but neither the sort syntax (e.g., `-created_at` vs `created_at:desc`) nor allowed fields per endpoint are specified.
- **MIN-004 (`§16.1`, `§16.3` Health Endpoints & Build Version)**: `§16.3` omits version/build info required by `SPEC-002 FR-004` (`OPS-001`), and `§16.1` does not state whether `/health` and `/ready` bypass `/api/v1` and public authentication.
- **MIN-005 (`§13.2` Idempotency Conflict Status & Optionality)**: `§13.2` does not specify the HTTP status code (`409` vs `422`) when `Idempotency-Key` is reused with a different body, nor whether `Idempotency-Key` is mandatory or optional on `POST` endpoints.
- **MIN-006 (`§7.3` Investigation Create Optionality)**: `§7.3` example requires `timeRange` and `serviceIds`, whereas `UC-005`/`UC-006` allow inheriting the parent incident's `time_window` and zero-service incidents.

---

## 7. Missing Endpoints or Contracts

1. **Go-to-Python Internal Read/Action APIs (`§8.2`)**: Evidence list, hypotheses list, latest report, report versions list, specific report version, SSE event replay (`since_seq`), review submission, feedback submission, audit events, and synthetic evaluations.
2. **Observability Provider Config & Connectivity (`UC-002`, `FR-040`–`FR-048`)**: Public & internal CRUD + `test-connection` endpoints with masked secrets.
3. **Model Provider Config & Connectivity (`UC-003`, `FR-140`–`FR-147`)**: Public & internal CRUD + `test-connection` endpoints with masked API keys.
4. **Synthetic Evaluation Endpoints (`UC-017`)**: Scenario listing, evaluation trigger, and result retrieval.
5. **Audit Trail & Metrics Endpoints (`FR-176`, `OPS-003`)**: Audit event query and operational metrics endpoints.
6. **RCA Markdown Export (`FR-163`)**: Endpoint or `Accept: text/markdown` contract.
7. **Internal Evidence Query Schemas (`§9.5`)**: Request/response schemas for `metrics/query`, `traces/query`, `deployments/query`, and `ProviderError`.
8. **SSE `resync_required` Event Contract (`§11.7`)**: Explicit event name and JSON payload.

---

## 8. Ambiguous API Behavior

1. **Review vs. Resume Sequencing (`§7.4` vs `§7.6`)**: Unclear if `POST .../review` with `needs_more_investigation` automatically resumes the graph or requires a follow-up `POST .../resume`.
2. **Incident Lifecycle Transitions (`§7.1`)**: Unclear whether `Open → Investigating → Resolved → Closed` transitions use `PATCH /api/v1/incidents/{incident_id}` or dedicated action endpoints.
3. **Idempotency-Key Enforcement (`§13.2`)**: Unclear whether missing `Idempotency-Key` returns `400`/`422` or degrades to non-idempotent execution, and whether mismatch returns `409` or `422`.
4. **Duplicate Dispatch HTTP Status (`§8.3`, `§10.2`)**: Unclear whether identical retry returns `200` or `202` and conflicting reuse returns `409`.
5. **Unauthenticated Health Probes (`§16.1`)**: Unclear if `/health` and `/ready` are unauthenticated for Podman/compose healthchecks.

---

## 9. Dispatch Reliability Assessment

- **Strengths**: Transactional outbox pattern (`§10.1`), `investigation_id` idempotency (`§10.2`), Python persisting initial state before `202 Accepted` (`§8.3`), and bounded exponential backoff (`§10.4`) directly address lost dispatches and duplicate graph runs.
- **Weaknesses**: Missing exact HTTP status distinction between idempotent retry (`202`) and conflicting input (`409`), missing outbox deadline-expiration reconciliation (leaving investigations stuck `queued`), and missing `dispatch_id` / `idempotency_key` fields in `§8.3` example payload.

---

## 10. SSE Reliability Assessment

- **Strengths**: REST explicitly remains authoritative (`§3.1`, `§11.7`, `API-AC-016`), `Last-Event-ID` replay is required (`§11.7`), heartbeats use SSE comments (`§11.8`), client disconnects do not cancel investigations (`§11.9`, `§15.2`), and terminal states close streams cleanly (`§11.9`).
- **Weaknesses**: Split-brain persistence ambiguity between Go (`§9.6`) and Python (`SPEC-004 §4.14`, `SPEC-005 §12.2`), missing `GET /internal/v1/investigations/{investigation_id}/events` replay route in `§8.2`, event name mismatches with `SPEC-002 §11.2`, undefined `resync_required` event schema (`§11.7`), and unaddressed browser `EventSource` authorization limitations (`§11.9`).

---

## 11. Security Assessment

- **Strengths**: Strict separation of public `/api/v1` (Go) vs private `/internal/v1` (Python/Go), distinct public/internal auth, backend-derived reviewer identity (`§7.6`, `§14.3`), no unbounded raw telemetry in list/SSE responses (`§7.3`, `§11.6`), and normalized error responses without stack traces/secrets (`§6.4`, `§15.4`).
- **Weaknesses**: Internal auth header (`X-Internal-Token` per `SPEC-005 ADR-002`) is omitted from `§4.6`/`§14.2`, concrete numeric request/payload/connection/rate limits are missing from `§14.4`, and browser SSE auth mechanism is unspecified.

---

## 12. OpenAPI and Event Schema Assessment

- **Strengths**: Mandates OpenAPI 3.1.x (`§18.1`), JSON Schema Draft 2020-12 (`§18.2`), separate public and internal OpenAPI specs, and CI contract validation (`API-AC-022`, `API-AC-023`).
- **Weaknesses**: `§18` directory layout (`contracts/events/`) and filenames conflict with `SPEC-007 §17` (`contracts/schemas/`), and `camelCase` examples in `SPEC-008` conflict with `SPEC-007 v1.1` `snake_case` schemas (`$ref` integration will fail without alignment).

---

## 13. Acceptance Criteria Assessment

`API-AC-001` through `API-AC-027` cover core functional, architectural, and SSE goals, but require refinement:
- **Needs Quantification**: `API-AC-020` (exact payload/query/timeout bounds), `API-AC-021` (stable cursor tie-breaker), `API-AC-026` (explicit `409`/`412` conflict semantics).
- **Missing ACs**: `Idempotency-Key` conflict rejection, `413`/`415` enforcement, stale `report_version` review rejection (`409`), `max_review_cycles` enforcement (`409`), and SSE unauthorized reconnect rejection (`401`/`403`).

---

## 14. Recommended Corrections

| Priority | Target Section(s) | Correction |
|---|---|---|
| **P0** | `§8.2` | Add Python internal read, review, feedback, audit, evaluation, and SSE replay (`GET .../events?since_seq=...`) endpoints required by the Go facade. |
| **P0** | `§5`–`§11` | Convert all JSON field names in examples and contracts from `camelCase` to `snake_case` per `SPEC-007 v1.1 §4.1`. |
| **P0** | `§8.2`, `§9.2` | Remove `POST /internal/v1/events` from `§8.2` (Go-to-Python); retain `POST /internal/v1/investigations/{investigation_id}/events` under `§9.2` (Python-to-Go). |
| **P0** | `§7`, `§8`, `§9` | Add endpoints for LGTM provider config/test (`UC-002`), model provider config/test (`UC-003`), synthetic evaluations (`UC-017`), audit events (`FR-176`), and report Markdown export (`FR-163`). |
| **P0** | `§3.2`, `§9.2`, `§9.5` | Resolve `SPEC-005 ADR-001` vs `SPEC-008 §9.2` observability gateway ownership via ADR; if Go owns it, define metrics/traces/deployments/`ProviderError` schemas. |
| **P1** | `§11.5`, `§18` | Align event type names with `SPEC-002 §11.2` / `SPEC-006 §21.1` and align `contracts/` directory structure with `SPEC-007 §17`. |
| **P1** | `§7.4`, `§7.6` | Align `needs_more_investigation` enum with `SPEC-007`, clarify `/review` vs `/resume` flow, and document `max_review_cycles` `409` enforcement. |
| **P1** | `§9.6`, `§11.7`, `§11.10` | Designate Python `sentinel_ai` as single event store per `SPEC-004`/`SPEC-005` and define the `resync_required` SSE event payload. |
| **P1** | `§4.6`, `§11.9`, `§14.2`, `§14.4` | Specify `X-Internal-Token` (`SPEC-005 ADR-002`), concrete numeric request/timeout/SSE limits, and browser-compatible SSE auth. |
| **P2** | `§6.3`, `§7.1`, `§12.4`, `§13.2`, `§16.3`, `§20` | Add `412`/`428` status codes, align `Incident` `time_window`/`affected_services`, define `sort` grammar, add build version to `/health`/`/ready`, and quantify `API-AC-*`. |

---

## 15. Unresolved Architectural Decisions Requiring Human Approval

1. **Observability Gateway Ownership (`SPEC-005 ADR-001` vs `SPEC-008 §9.2`)**: Should Go own all Grafana LGTM HTTP adapters (`SPEC-008 §9.2`) or should Python own them (`SPEC-005 ADR-001`, currently implemented in `src/providers/`)?
2. **Wire Format Naming (`SPEC-007 v1.1` `snake_case` vs `SPEC-008` `camelCase`)**: Confirm `snake_case` across both public and internal APIs (consistent with `SPEC-007 v1.1`), or approve an explicit Go translation layer.
3. **Authoritative Event Store (`SPEC-004 §4.14`/`SPEC-005 §12.2` vs `SPEC-008 §9.6`)**: Confirm Python `sentinel_ai.investigation_events` is the single durable event store (queried by Go on `Last-Event-ID` reconnect), rather than duplicating event persistence in Go.
4. **Review-to-Resume Trigger (`§7.4` vs `§7.6`)**: Should `POST /api/v1/investigations/{investigation_id}/review` with `needs_more_investigation` automatically queue resumption (`SPEC-006 §15.2`), or require an explicit follow-up `POST .../resume` call?
5. **Browser SSE Authentication (`§11.9`)**: Confirm whether the Next.js frontend uses `fetch`-based SSE with `Authorization` headers or `HttpOnly` session cookies (since native `EventSource` cannot set custom headers).

---

## 16. Final Approval Recommendation

**Recommendation: `Do Not Approve` (Status: `Blocked`)**

`SPEC-008` must be revised to resolve `CRIT-001`–`CRIT-004`, reconcile the `SPEC-005 ADR-001` and `SPEC-007 v1.1` conflicts, and obtain human sign-off on the 5 unresolved architectural decisions in Section 15 before implementation or OpenAPI generation begins.
