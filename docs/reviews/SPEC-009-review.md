# SPEC-009 Architecture & UX Review: UI/UX and Frontend Architecture

| Field | Value |
|---|---|
| Document Reviewed | `specs/spec9.md` (SPEC-009 v1.0 — Target path: `docs/04-frontend/ui-ux-and-frontend-architecture.md`) |
| Review Date | 2026-12-08 |
| Reviewer | SentinelAI Architecture & UX Review |
| Overall Status | **PASS WITH CHANGES** |
| Final Approval Recommendation | **Approve with Changes** — Address the Critical missing P0 evaluation screen and Major SPEC-008 v1.1 / SSE / UX contract alignments before Gate 2 frontend implementation |

> **Repository Path & Prerequisite Note**:
> - `AGENTS.md` and `SPECIFICATION_STATUS.md` are **not present** in the repository.
> - `docs/04-frontend/ui-ux-and-frontend-architecture.md` does **not exist** at that path; all specifications reside at `specs/spec1.md` through `specs/spec9.md`. This review evaluates `specs/spec9.md` against `specs/spec1.md`–`specs/spec8.md` (`SPEC-008 v1.1`).

---

## 1. Review Summary

`SPEC-009` provides a solid, disciplined frontend architecture for SentinelAI. Its strongest qualities are:

- **Strict Service Boundary (`§4.3`, `§13`)**: All browser communication goes exclusively through the Go public API (`SPEC-008`); direct Python, PostgreSQL, or Grafana LGTM access is prohibited.
- **REST Authoritative / SSE Progress Split (`§7.1`–`§7.5`)**: Explicitly treats REST as the source of truth, handles duplicate events and browser disconnects without cancelling investigations, and recovers from gaps via REST.
- **Evidence-First & Honest Uncertainty UX (`§2.1`, `§6.6`–`§6.8`, `§9.1`)**: Separates observed facts from hypotheses/recommendations, surfaces contradicting and missing evidence, prevents treating missing telemetry as negative evidence, and avoids presenting LLM confidence as calibrated probability.
- **State Separation & Security (`§8`, `§13`)**: Cleanly separates server, UI, form, and connection state, requires runtime validation of network payloads, masks secrets, and forbids credential storage in `localStorage`/`sessionStorage`.

However, `SPEC-009` has **1 Critical finding** (missing P0 Synthetic Evaluation screen for `UC-017`), **7 Major findings** (SSE `resync_required` and `fetch`-SSE auth omissions, event name drift vs `SPEC-008 v1.1`, `POST .../feedback` vs `POST .../review` conflation, `max_review_cycles` & `needs_more_investigation` workflow gaps, `FR-163` Markdown export omission, `RCAReport` 12-section alignment, and non-quantitative `UI-AC` thresholds), and **5 Minor findings** that must be resolved before frontend implementation begins.

---

## 2. Overall Status

**Status: `PASS WITH CHANGES`**

The overall Next.js/TypeScript architecture, UX principles, and Go-gateway boundary are sound and consistent with `SPEC-001`–`SPEC-008`. Targeted revisions are needed to cover all P0 MVP use cases (`UC-017`), align SSE event names and `resync_required` / auth mechanics with `SPEC-008 v1.1`, and make acceptance criteria objectively measurable.

---

## 3. Critical Findings

### CRIT-001: Missing Screen, Route, and Acceptance Criteria for P0 Use Case `UC-017` (Synthetic Evaluations)
- **Severity**: Critical
- **Affected section**: `§5.1`, `§5.3`, `§6`, `§18.1`, `§19`
- **Explanation**: `SPEC-003 §3` (`UC-017`, `UC-AC-017`) designates triggering and inspecting synthetic incident evaluation scenarios and results as a **P0 MVP** requirement, and `SPEC-008 v1.1 §7.9` exposes `GET /api/v1/evaluations/scenarios` and `GET/POST /api/v1/evaluations/runs`. `SPEC-009` contains no navigation item, route (`/evaluations`), screen specification, or `UI-AC` for synthetic evaluations.
- **Why it matters**: A P0 MVP user journey (`UC-017`) cannot be completed through the UI if it is omitted from `SPEC-009` scope (`§18.1`).
- **Recommended correction**: Add `/evaluations` to `§5.1` (Primary Navigation) and `§5.3` (Route Map), add a `§6.12 Synthetic Evaluations` screen specification (list scenarios, trigger evaluation run, inspect pass/fail metrics), include it in `§18.1`, and add a corresponding `UI-AC`.

---

## 4. Major Findings

### MAJ-001: SSE Event Names and `resync_required` / Auth Mechanics Diverge from `SPEC-008 v1.1`
- **Severity**: Major
- **Affected section**: `§4.1`, `§6.5 (C)`, `§7.2`, `§7.3`, `§7.4`
- **Explanation**:
  1. `§6.5 (C)` references legacy event descriptions (*"Stage changed"*, *"Investigator task started or completed"*, *"Hypotheses generated or evaluated"*, *"Additional evidence requested"*) instead of the canonical `SPEC-002 §11.2` / `SPEC-006 §21.1` / `SPEC-008 v1.1 §11.5` event types (`investigator_started`, `investigator_completed`, `hypothesis_generated`, `hypothesis_evaluated`, `additional_evidence_required`, `review_requested`).
  2. `§7.2`–`§7.4` do not explicitly handle the `resync_required` SSE event (`SPEC-008 v1.1 §11.7`), which is emitted when `Last-Event-ID` predates retained event history.
  3. `§7.2` does not address `SPEC-008 v1.1 §11.9` regarding browser `EventSource` limitations: native `EventSource` cannot send custom `Authorization` headers on initial connect or reconnect.
- **Why it matters**: Using native `EventSource` with Bearer auth will fail `401` on protected deployments, and unhandled `resync_required` events or mismatched event names will break live timeline updates.
- **Recommended correction**: Update `§6.5 (C)` to reference `SPEC-008 v1.1 §11.5` canonical event names, add explicit handling for `resync_required` (trigger REST refetch + reset `Last-Event-ID`) in `§7.4`, and specify `fetch`-based SSE (or `HttpOnly` session cookies) for authenticated SSE streams per `SPEC-008 v1.1 §11.9`.

### MAJ-002: Conflation of Human Review (`POST .../review`) and Post-Report Feedback (`POST .../feedback`)
- **Severity**: Major
- **Affected section**: `§6.9`
- **Explanation**: `§6.9` states *"Optional reviewer comments or feedback, where supported"* inside the Human Review screen, conflating two distinct `SPEC-002` / `SPEC-008` operations:
  - `POST /api/v1/investigations/{investigation_id}/review` (`FR-172`–`FR-174`, `SPEC-008 §7.6`): Lifecycle-changing review (`accepted`, `rejected`, `needs_more_investigation`) valid only in `waiting_for_review` and bound to `report_version`.
  - `POST /api/v1/investigations/{investigation_id}/feedback` (`FR-175`, `SPEC-008 §7.7`): Non-mutating evaluation feedback (`category`, `rating`, `comments`) that does not alter investigation status.
- **Why it matters**: Combining them into one form/endpoint causes invalid state errors (`409`) when engineers submit feedback on `completed` or `inconclusive` investigations.
- **Recommended correction**: Separate Human Review (`POST .../review`) from Investigation Feedback (`POST .../feedback`) in `§6.9` (or add a dedicated Feedback panel in `§6.8`/`§6.9` available on completed/inconclusive reports).

### MAJ-003: Missing `max_review_cycles` (`3`) Enforcement UX and `/review` vs `/resume` Distinction
- **Severity**: Major
- **Affected section**: `§6.5 (E)`, `§6.9`
- **Explanation**: `SPEC-006 §13.3` and `SPEC-008 v1.1 §7.6` cap additional-investigation review cycles at `max_review_cycles = 3` (returning `409 Conflict` when exhausted) and specify that `needs_more_investigation` via `POST .../review` automatically queues resumption, whereas `POST .../resume` is for `paused`, `failed`, or `cancelled` checkpoints (`SPEC-008 v1.1 §7.4`). `SPEC-009 §6.5 (E)` and `§6.9` do not surface `review_cycles_used` / `max_review_cycles`, nor do they distinguish when "Resume" vs "Request additional investigation" should be enabled.
- **Why it matters**: Users may attempt a 4th review cycle only to hit an unexpected `409`, or confuse `Resume` with `Request additional investigation`.
- **Recommended correction**: Specify in `§6.9` that the UI displays remaining review cycles (`review_cycles_used / max_review_cycles`), disables/explains `needs_more_investigation` when exhausted, and handles `409` gracefully; clarify in `§6.5 (E)` that `Resume` is enabled only for `paused`/`failed`/`cancelled` states.

### MAJ-004: Missing RCA Markdown Export (`FR-163`) and 12-Section Contract Alignment
- **Severity**: Major
- **Affected section**: `§6.8`
- **Explanation**:
  1. `SPEC-002 FR-163` and `SPEC-008 v1.1 §7.3` provide `GET /api/v1/investigations/{investigation_id}/report/markdown` (and `Accept: text/markdown`), but `§6.8` does not include a Markdown export action.
  2. `§6.8` lists 11 presentation areas, omitting explicit mapping to `RCAReport` fields in `SPEC-007` / `SPEC-002 §9.2` (12-section report, including `superseded` badge on historical versions and `inconclusive` outcome styling).
- **Why it matters**: Engineers cannot export RCA reports as Markdown from the UI (`FR-163`), and historical `superseded` reports could be mistaken for current conclusions.
- **Recommended correction**: Add a "Download / Export Markdown" action in `§6.8` backed by `/report/markdown`, and explicitly require displaying `superseded` status on non-latest versions and `inconclusive` outcome banners.

### MAJ-005: Missing Service Activate/Deactivate Actions (`UC-004`, `FR-037`) and Incident Lifecycle Guardrails (`UC-018`)
- **Severity**: Major
- **Affected section**: `§6.4`, `§6.10`
- **Explanation**:
  - `§6.10` (Service Registry) omits explicit activate/deactivate controls required by `SPEC-002 FR-037` and `SPEC-003 UC-004`.
  - `§6.4` (Incident Detail) does not explicitly state the `SPEC-002 §3.2` incident lifecycle transitions (`open -> investigating -> resolved -> closed`, plus `resolved -> open`) or the `BR-001` invariant that accepting an RCA report does **not** automatically mark the parent incident `resolved`.
- **Why it matters**: Without explicit lifecycle guardrails in `§6.4`, the UI may imply that accepting a report closes the incident or fail to provide valid transition controls.
- **Recommended correction**: Add service activate/deactivate actions to `§6.10` and explicitly document valid incident lifecycle transitions and the non-auto-resolve invariant (`BR-001`) in `§6.4`.

### MAJ-006: Missing Explicit XSS / Unsafe URL Sanitization Rules for Untrusted Telemetry & `raw_ref`
- **Severity**: Major
- **Affected section**: `§6.6`, `§6.8`, `§13`
- **Explanation**: `§6.6` requires rendering untrusted telemetry as data and displaying source references safely, and `§13` forbids unsafe HTML rendering. However, `SPEC-009` does not explicitly forbid `dangerouslySetInnerHTML`, require safe Markdown rendering (disabling raw HTML passthrough in RCA report Markdown/text), or restrict `raw_ref` / provenance links to `http:`/`https:` (preventing `javascript:` URI injection).
- **Why it matters**: Telemetry snippets from compromised or noisy workloads are untrusted input (`SPEC-001 §10.4`, `SPEC-002 SR-008`) and represent a primary XSS vector in SRE dashboards.
- **Recommended correction**: Explicitly prohibit `dangerouslySetInnerHTML` and raw HTML in Markdown renderers, and require URL scheme allowlisting (`http://`, `https://`) for clickable `raw_ref` links in `§6.6` and `§13`.

### MAJ-007: Non-Quantitative Acceptance Criteria (`UI-AC-027`–`UI-AC-029`) and Missing E2E/Contract Checks
- **Severity**: Major
- **Affected section**: `§16.4`, `§19`
- **Explanation**:
  - `UI-AC-027` ("keyboard accessible"), `UI-AC-028` ("desktop and smaller viewport sizes"), and `UI-AC-029` ("Large evidence payloads are not loaded unnecessarily") lack measurable pass/fail thresholds.
  - `§19` omits explicit `UI-AC`s for: `Idempotency-Key` duplicate prevention on `POST` mutations, `resync_required` SSE recovery, `FR-163` Markdown export, `UC-017` synthetic evaluations, and `401`/`403` auth error handling.
- **Why it matters**: QA engineers cannot write deterministic E2E or accessibility assertions without concrete thresholds.
- **Recommended correction**: Quantify `UI-AC-027` (WCAG 2.2 AA automated + keyboard tab-order pass), `UI-AC-028` (zero horizontal overflow at `1280x800` desktop and `768x1024` tablet), and `UI-AC-029` (paginated `limit <= 100`, no eager raw payload fetch), and add the missing `UI-AC` entries.

---

## 5. Minor Findings

- **MIN-001 (`Header`, `§1.1`)**: `SPEC-004` (Domain Model) and `SPEC-006` (Investigation Workflow) are omitted from the Parent Specifications list in the header and `§1.1`, even though `§6.10` cites `SPEC-004` and `§6.5` renders `SPEC-006` stages, iterations, and `paused` states.
- **MIN-002 (`§6.3`)**: Incident Creation does not explicitly state that `affected_services` may be empty (zero-service incidents per `SPEC-003 UC-005`) or that `time_window` requires `end_time > start_time` in UTC (`SPEC-002 FR-014`).
- **MIN-003 (`§6.4`, `§6.9`, `§8.2`)**: Does not mention sending `Idempotency-Key` headers on mutating `POST` requests (`SPEC-008 §13.2`) or handling `ETag` / `If-Match` `412 Precondition Failed` on concurrent incident updates (`SPEC-008 §13.3`).
- **MIN-004 (`§8.3`)**: Should explicitly reference `SPEC-007 v1.1` `snake_case` JSON contracts and `contracts/openapi/` + `contracts/schemas/` as the source for TypeScript type generation and runtime schema validation.
- **MIN-005 (`§6.1`)**: Dashboard mentions *"Investigation status distribution"* and *"Active investigation count"*, which are not yet provided as a dedicated aggregate endpoint in `SPEC-008` (only `/api/v1/metrics` returns basic counts, or the UI must aggregate from bounded lists / a future summary endpoint). Clarify how dashboard counts are sourced without implying unimplemented backend endpoints.

---

## 6. Cross-Specification Conflicts

| Conflict Area | SPEC-009 | Authoritative Spec | Resolution Needed |
|---|---|---|---|
| **SSE Event Names (`§6.5 C`)** | `stage_changed`, `investigator_task_started`, `hypotheses_generated`, `additional_evidence_requested` | `SPEC-002 §11.2`, `SPEC-006 §21.1`, `SPEC-008 v1.1 §11.5` (`investigator_started`, `investigator_completed`, `hypothesis_generated`, `hypothesis_evaluated`, `additional_evidence_required`, `review_requested`) | Update `SPEC-009 §6.5 C` to canonical names. |
| **Synthetic Evaluations (`UC-017`)** | Omitted from navigation, routes, screens, and `UI-AC` | `SPEC-003 UC-017` (P0), `SPEC-008 v1.1 §7.9` | Add `/evaluations` screen and `UI-AC` to `SPEC-009`. |
| **Review vs Feedback (`§6.9`)** | Blends review comments and feedback | `SPEC-002 FR-172`–`FR-175`, `SPEC-008 v1.1 §7.6`–`§7.7` | Separate `POST .../review` and `POST .../feedback` workflows. |
| **Browser SSE Auth (`§7.2`)** | Unspecified `EventSource` mechanics | `SPEC-008 v1.1 §11.9` (`fetch`-based SSE or `HttpOnly` cookies) | Document `fetch`-SSE / cookie auth compatibility. |

---

## 7. Missing Requirements

1. **Synthetic Evaluation UI (`UC-017`)**: Screen to list scenarios, trigger evaluation runs, and view evaluation results.
2. **RCA Markdown Export (`FR-163`)**: Download/copy Markdown action in `§6.8`.
3. **SSE `resync_required` Handling (`SPEC-008 v1.1 §11.7`)**: Client reaction to retention-gap events.
4. **Review Cycle Exhaustion UI (`SPEC-006 §13.3`)**: Displaying `review_cycles_used / max_review_cycles` (`3`) and disabling further cycles cleanly.
5. **Service Activate/Deactivate UI (`UC-004`, `FR-037`)**: Explicit toggle/action in `§6.10`.
6. **Audit Trail Viewer (`FR-176`, `SPEC-008 v1.1 §7.9`)**: Optional or Settings-linked view for `GET /api/v1/audit-events`.

---

## 8. Ambiguous Requirements

1. **Dashboard Metrics Sourcing (`§6.1`)**: Unclear whether dashboard counts/distributions come from `/api/v1/metrics` or client aggregation over paginated `/api/v1/incidents` & `/api/v1/investigations`.
2. **Review vs Resume Controls (`§6.5 E` vs `§6.9`)**: Unclear which statuses enable `Resume` (`paused`/`failed`/`cancelled`) vs `Review` (`waiting_for_review`).
3. **Client-Side Caching vs REST Reconciliation (`§7.5`, `§8.2`)**: Unclear how `Idempotency-Key` is generated/retried on user double-clicks or transient network failures.

---

## 9. Acceptance Criteria Review

`UI-AC-001` through `UI-AC-032` cover the core architecture, SSE resilience, evidence provenance, and human review flows well. However:
- **Needs Quantification**: `UI-AC-027` (WCAG 2.2 AA + keyboard pass), `UI-AC-028` (`1280x800` desktop + `768x1024` tablet with no horizontal overflow), `UI-AC-029` (paginated `limit <= 100`, bounded snippet rendering).
- **Missing ACs**: `UC-017` evaluations UI, `FR-163` Markdown export, `resync_required` SSE recovery, `Idempotency-Key` mutation deduplication, and `401`/`403` auth failure handling.

---

## 10. Recommended Corrections

| Priority | Target Section(s) | Correction |
|---|---|---|
| **P0** | `§5.1`, `§5.3`, `§6`, `§18.1`, `§19` | Add `/evaluations` screen and `UI-AC` for P0 `UC-017` (Synthetic Evaluations). |
| **P1** | `§6.5 (C)`, `§7.2`, `§7.4` | Align SSE event names with `SPEC-008 v1.1 §11.5`, add `resync_required` handling, and specify `fetch`-SSE / `HttpOnly` cookie auth per `SPEC-008 v1.1 §11.9`. |
| **P1** | `§6.9` | Separate `POST .../review` from `POST .../feedback`, display `review_cycles_used / max_review_cycles` (`3`), and handle `409` exhaustion. |
| **P1** | `§6.8` | Add Markdown export (`FR-163`), `superseded` badge on historical versions, and explicit 12-section `RCAReport` alignment. |
| **P1** | `§6.4`, `§6.10` | Add service activate/deactivate (`FR-037`), incident lifecycle transitions (`SPEC-002 §3.2`), and `BR-001` non-auto-resolve rule. |
| **P1** | `§6.6`, `§13` | Prohibit `dangerouslySetInnerHTML` / raw HTML Markdown passthrough and allowlist `http:`/`https:` schemes on `raw_ref` links. |
| **P1** | `§19` | Quantify `UI-AC-027`–`UI-AC-029` and add missing `UI-AC`s (`UC-017`, `FR-163`, `resync_required`, `Idempotency-Key`, auth errors). |
| **P2** | `Header`, `§1.1`, `§6.1`, `§6.3`, `§8.3` | Add `SPEC-004` & `SPEC-006` to parent specs, document zero-service & UTC `time_window` rules in `§6.3`, reference `SPEC-007 v1.1` `snake_case` + `contracts/` in `§8.3`, and clarify dashboard data sourcing in `§6.1`. |

---

## 11. Final Approval Recommendation

**Recommendation: `Approve with Changes` (Overall Status: `PASS WITH CHANGES`)**

`SPEC-009` has a strong architectural and UX foundation. Once the Critical `UC-017` omission and Major `SPEC-008 v1.1` / SSE / security / `UI-AC` revisions above are incorporated, `SPEC-009` will be ready for Gate 1 planning and frontend implementation.
