# Specification Review: SPEC-003 (Use Cases and User Journeys)

| Metadata | Value |
|---|---|
| **Reviewed Document** | `SPEC-003: Use Cases and User Journeys` (v1.0, located at `specs/spec3.md`; target path `docs/00-overview/use-cases.md`) |
| **Reference Documents** | `SPEC-001: Product Vision and Scope` (`specs/spec1.md`), `SPEC-002: Software Requirements Specification` (`specs/spec2.md`) |
| **Review Date** | 2026-12-06 |
| **Recommendation** | **Approve with Changes** |

> [!NOTE]
> Repository path note: `AGENTS.md` was not present in the workspace root, and the specifications are located in `specs/spec1.md`, `specs/spec2.md`, and `specs/spec3.md` rather than `docs/00-overview/`. No source specifications or application code were modified during this review.

---

## 1. Overall Assessment

`SPEC-003` provides a strong, actor-oriented translation of `SPEC-001` and `SPEC-002` into 17 use cases (`UC-001`–`UC-017`), 5 end-to-end user journeys (`J-001`–`J-005`), 12 cross-cutting business rules (`UC-BR-001`–`UC-BR-012`), global error-handling principles, and acceptance criteria (`UC-AC-001`–`UC-AC-017`).

**Strengths:**
- Clear separation between MVP scope and deferred capabilities (`§2.1`: manual investigation initiation, read-only observability, single-user/local admin, inconclusive outcomes permitted).
- Strong coverage of core resilience and AI safety themes: partial telemetry failure (`UC-015`), AI provider failure and malformed output rejection (`UC-016`), checkpointed recovery (`UC-013`), cancellation (`UC-014`), and version-bound human review (`UC-012`).
- Explicit business rules (`UC-BR-001`–`UC-BR-012`) that reinforce `SPEC-001` principles (evidence before conclusions, no fabricated root causes, advisory-only recommendations).

**Key Gaps Requiring Resolution:**
1. **Cross-spec numbering conflict** (`SPEC-004`–`SPEC-020`) across `SPEC-001`, `SPEC-002`, and `SPEC-003`.
2. **Missing use cases** for Incident Lifecycle management (viewing, updating, resolving, closing, reopening) and Service Registry management (updating, activating, deactivating).
3. **Contradictory cancellation/resumption rule** between `UC-013` and `SPEC-002 BR-013`.
4. **Precondition/flow contradiction** in `UC-001` (PostgreSQL availability) and **premature implementation details** (`PostgreSQL`, `REST API`) in behavioral use cases.
5. **Traceability and verifiability gaps**: use cases reference generic requirement categories rather than SRS IDs (`FR-*`, `NFR-*`, `ERR-*`, `BR-*`), and `UC-AC-001`–`UC-AC-017` lack objective pass/fail criteria.

---

## 2. Findings Grouped by Severity

### Critical Findings

*None.* No critical security or foundational vision contradictions were found that invalidate the product direction.

---

### High Findings

#### H-01: Subsequent Specification Numbering Conflict Across SPEC-001, SPEC-002, and SPEC-003
- **Affected Sections:** `SPEC-003 §10` (lines 883–893); `SPEC-002 §22` (lines 976–996); `SPEC-001 §12` (lines 456–471).
- **Why It Matters:** `SPEC-003 §10` defines `SPEC-004` through `SPEC-012` (e.g., `SPEC-004: Domain Model and Data Architecture`, `SPEC-006: Investigation Workflow Specification`, `SPEC-008: API Specification`). Meanwhile, `SPEC-002 §22` defines `SPEC-004` through `SPEC-020` with different titles and numbers (`SPEC-004: System Architecture`, `SPEC-007: Data Architecture and ERD`, `SPEC-011: LangGraph Investigation Workflow`, `SPEC-014: Frontend UX`), and `SPEC-001 §12` defines `SPEC-004`–`SPEC-015` with yet another numbering. Downstream specs and traceability matrices cannot reliably reference `SPEC-004+` without ambiguity.
- **Proposed Correction:** Adopt `SPEC-002 §22` (`SPEC-004`–`SPEC-020`) as the canonical specification index, update `SPEC-003 §10` to match those IDs/titles, and **update `SPEC-001 §12`** (or add an explicit superseding note in `SPEC-002 §22` / `SPEC-003 §10`).

#### H-02: Missing Incident Lifecycle Use Cases (View, Filter, Update, Resolve, Close, Reopen)
- **Affected Sections:** `SPEC-003 §3`, `§4` (`UC-005`), `§5` (`J-001`); `SPEC-002 §3.2` (`FR-016`–`FR-021`).
- **Why It Matters:** `SPEC-002 §3.2` mandates a full Incident Lifecycle (`Open → Investigating → Resolved → Closed`, reopenable with an auditable status change) and explicitly requires that *"An incident must not be marked resolved solely because an AI investigation completed. An engineer must control resolution and closure."* `SPEC-003` only has `UC-005: Create an Incident`. There is no use case or journey step covering incident filtering/editing, invalid transition rejection (`FR-021`), engineer-controlled resolution/closure, or reopening a resolved incident.
- **Proposed Correction:** Add `UC-018: Manage Incident Lifecycle` (covering view, filter, update, resolve, close, and reopen with audit trail) or expand `UC-005` / `J-001` with explicit post-investigation incident resolution steps and an explicit rule in `§6` (`UC-BR-013`: AI investigation completion does not resolve the parent incident).

#### H-03: Missing Service Lifecycle Use Cases (Update, Activate, Deactivate) & Actor Mismatch
- **Affected Sections:** `SPEC-003 §4` (`UC-004`, lines 194–226); `SPEC-002 §4` (`FR-030`, `FR-037`).
- **Why It Matters:** `SPEC-002 FR-037` is a `P0` requirement: *"The system MUST support service activation and deactivation."* `SPEC-003` covers only initial service registration (`UC-004`) and omits service updates, deactivation/reactivation, and what happens when an incident references a deactivated service. Additionally, `SPEC-002 FR-030` assigns service registration to **Administrator**, whereas `UC-004` assigns Primary Actor to **Engineer**.
- **Proposed Correction:**
  1. Expand `UC-004` (or add a dedicated service management use case) to cover updating telemetry identifiers and activating/deactivating services.
  2. Clarify in `UC-004` (and/or **update `SPEC-002 FR-030`**) whether Engineer, Administrator, or both may register and manage services.

#### H-04: Precondition vs. Alternative Flow Contradiction in `UC-001`
- **Affected Sections:** `SPEC-003 §4` (`UC-001`, lines 92–95 vs. line 112).
- **Why It Matters:** `UC-001` lists `"PostgreSQL is accessible"` as a **Precondition**, yet its Alternative Flow (line 112) handles `"Database initialization fails: show a clear setup error without claiming successful initialization."` A precondition must hold before the use case begins; if it is assumed true, the database failure flow is unreachable.
- **Proposed Correction:** Remove `"PostgreSQL is accessible"` from `UC-001` Preconditions and verify database connectivity/initialization inside Main Flow Step 2 (`SentinelAI checks the availability of its core components, including the database`).

---

### Medium Findings

#### M-01: Contradictory Resume Behavior for Cancelled Investigations (`UC-013` vs. `SPEC-002 BR-013`)
- **Affected Sections:** `SPEC-003 §4` (`UC-013`, lines 540, 557); `SPEC-002 §13` (`BR-013`, line 649).
- **Why It Matters:** `UC-013` Alternative Flow (line 557) states: *"Investigation is already completed or cancelled: reject the resume action."* However, `SPEC-002 BR-013` states: *"A cancelled investigation must not silently resume without an explicit resume action"*—which implies explicit resumption of a cancelled investigation *may* be permitted, whereas `UC-013` forbids it outright.
- **Proposed Correction:** Explicitly decide whether `Cancelled` is a terminal state (non-resumable) or explicitly resumable, and align both `UC-013` (line 557) and **`SPEC-002 BR-013` / `§7.2`** so the transition matrix is unambiguous.

#### M-02: Ambiguous Investigation Lifecycle States & Transitions in `UC-006`, `UC-007`, `UC-012`, `UC-016`
- **Affected Sections:** `SPEC-003 §4` (`UC-006` line 294, `UC-012` lines 497/517, `UC-016` line 663); `SPEC-002 §7.2` (lines 361–373).
- **Why It Matters:** `SPEC-002 §7.2` defines 9 statuses (`Pending`, `Queued`, `Running`, `Waiting for review`, `Paused`, `Completed`, `Inconclusive`, `Failed`, `Cancelled`), but `SPEC-003` uses vague phrases (`"reviewable state"`, `"eligible execution state"`, `"appropriate paused or failed state"`):
  - In `UC-012`, it is unclear whether `Inconclusive` transitions to `Waiting for review` (as `J-004` implies an engineer can accept an inconclusive outcome or request more investigation), and what status results from **Accept** vs. **Reject** (both `Completed`? Or does `Reject` remain `Completed` with a rejected review?).
  - In `UC-016`, it is unclear when an AI provider failure transitions to `Paused` (recoverable) vs. `Failed` (terminal/error).
- **Proposed Correction:** Explicitly reference the canonical `SPEC-002 §7.2` status names in `UC-006`, `UC-012`, `UC-013`, `UC-014`, and `UC-016`, and define the exact transition outcomes for Accept, Reject, Request Additional Investigation, and `Inconclusive` review.

#### M-03: Premature Implementation Details in Behavioral Use Cases
- **Affected Sections:** `SPEC-003 §1` (line 29), `UC-001` (line 95), `UC-008` (line 376).
- **Why It Matters:** `SPEC-003 §1` states the document defines product behavior, not implementation details. Yet `UC-001` names `"PostgreSQL"` and `UC-008` names `"REST API"`.
- **Proposed Correction:** Replace `"PostgreSQL"` in `UC-001` with `"the configured relational database"` and `"REST API"` in `UC-008` with `"the authoritative backend state endpoint/service"`.

#### M-04: Missing Failure & Security Edge Cases (`UC-005`, `UC-007`, `UC-012`, `UC-014`)
- **Affected Sections:** `SPEC-003 §4` (`UC-005`, `UC-007`, `UC-012`, `UC-014`).
- **Why It Matters:**
  - `UC-005` allows unassociated incidents (*"unless the incident is explicitly allowed to remain unassociated"*), but `UC-006`/`UC-007` do not define what happens when an investigation starts on an incident with zero associated services.
  - `UC-007` does not explicitly cover **untrusted telemetry / prompt injection** (`SPEC-002 BR-015`, `SR-008`) or **sensitive telemetry redaction** (`SR-009`), nor distinguish **evidence-size budget exhaustion** (`ERR-012`) from **time/iteration budget exhaustion** (`ERR-007`).
  - `UC-014` (Cancel) does not state whether `Waiting for review` or `Paused` investigations are cancellable.
- **Proposed Correction:** Add explicit alternative flows for zero-service incidents in `UC-006`/`UC-007`, prompt-injection/untrusted-input & redaction handling in `UC-007`/`§6`, and `Paused`/`Waiting for review` cancellation rules in `UC-014`.

#### M-05: Missing Explicit SRS Requirement ID Traceability
- **Affected Sections:** `SPEC-003 §4` (`Related requirements` on `UC-001`–`UC-017`), `§9` (lines 863–878).
- **Why It Matters:** Each use case lists only prose categories (e.g., `"Incident management and business rules"`) rather than concrete SRS IDs (`FR-010`–`FR-021`, `BR-001`, `ERR-008`). Without explicit IDs, `SPEC-003 §9` traceability cannot be audited objectively.
- **Proposed Correction:** Replace prose `Related requirements` lines in `UC-001`–`UC-017` with exact SRS IDs (e.g., `FR-010–FR-014, BR-001`) and map `UC-001`–`UC-017` to `SPEC-002 §20` `AC-001`–`AC-012`.

#### M-06: Non-Verifiable Acceptance Criteria (`UC-AC-001`–`UC-AC-017`)
- **Affected Sections:** `SPEC-003 §8` (lines 841–862).
- **Why It Matters:** `UC-AC-001`–`UC-AC-017` are one-sentence capability statements rather than objective, testable acceptance criteria (no preconditions, observable assertions, or failure-mode checks). For instance, `UC-AC-007` omits budget/limit enforcement, and `UC-AC-015` omits verifying that healthy providers' evidence is preserved.
- **Proposed Correction:** Convert `UC-AC-001`–`UC-AC-017` to structured Given/When/Then criteria (or explicitly cross-reference `SPEC-002 §20` `AC-001`–`AC-012` and add measurable assertions for the remaining UCs).

---

### Low Findings

#### L-01: Priority Mismatch for `UC-017` (Synthetic Incident Evaluation)
- **Affected Sections:** `SPEC-003 §3` (line 79, `UC-017` marked `P1`); `SPEC-002 §19` (`AIQ-008`, `AIQ-009` marked `P0`) and `§20` (`AC-012` in MVP Acceptance Criteria).
- **Why It Matters:** `SPEC-002` treats synthetic evaluation as part of MVP acceptance (`AC-012`) and `P0` AI quality requirements, whereas `SPEC-003` marks `UC-017` as `P1`.
- **Proposed Correction:** Align priority by either promoting `UC-017` to `P0` in `SPEC-003 §3` or clarifying in **`SPEC-002 §20` (`AC-012`)** that synthetic evaluation is `P1` post-initial-flow.

#### L-02: Metadata Target Path vs. Repository Path & TLS Scope
- **Affected Sections:** `SPEC-003` Metadata table (line 11: `docs/00-overview/use-cases.md`), `UC-002` (line 138: *"relevant TLS settings"*).
- **Why It Matters:** The repository currently stores specs in `specs/spec1.md`–`spec3.md` while metadata references `docs/00-overview/use-cases.md`. Additionally, `UC-002` introduces TLS configuration, which is implied by `SPEC-002 SR-003`/`SR-013` but not explicitly listed in `SPEC-002 §5.1` (`FR-040`–`FR-048`).
- **Proposed Correction:** Standardize document paths when `docs/` is created, and optionally add TLS configuration explicitly to `SPEC-002 §5.1` or note it under `SR-013`.

---

## 3. Missing Requirements or Use Cases Summary

| Gap | Source Reference | Proposed Addition |
|---|---|---|
| Incident viewing, filtering, updating, resolving, closing, reopening | `SPEC-002 FR-016–FR-021`, `§3.2` | Add `UC-018: Manage Incident Lifecycle` |
| Service updating, activation, and deactivation | `SPEC-002 FR-037` | Expand `UC-004` or add `UC-019: Manage Service Lifecycle` |
| Explicit rule that AI completion never auto-resolves incidents | `SPEC-002 §3.2` | Add `UC-BR-013` in `SPEC-003 §6` |
| Zero-service incident investigation behavior | `SPEC-002 FR-015`, `UC-005` | Add alternative flow in `UC-006` / `UC-007` |
| Untrusted telemetry / prompt-injection & redaction enforcement | `SPEC-002 BR-015`, `SR-008`, `SR-009` | Add explicit step/rule in `UC-007` / `§6` |

---

## 4. Traceability Gaps Summary

| `SPEC-002` Requirement / Rule | Status in `SPEC-003` |
|---|---|
| `FR-016`–`FR-021` (Incident view/filter/update/transitions) | Missing dedicated UC |
| `FR-037` (Service activation/deactivation) | Missing UC/flow |
| `FR-146` (Track model usage) | Not mentioned in `UC-007` or `UC-016` |
| `BR-013` (Cancelled investigation resume semantics) | Contradicted by `UC-013` line 557 |
| `BR-015`, `SR-008`, `SR-009` (Untrusted telemetry & redaction) | Not explicitly reflected in `UC-007` or `UC-BR-*` |
| `UC-001`–`UC-017` `Related requirements` | Prose-only; missing concrete SRS IDs |

---

## 5. Cross-Specification Impacts (SPEC-001 & SPEC-002)

Per change-management rules, the following items require explicit updates in `SPEC-001` or `SPEC-002` if resolved there:
1. **`SPEC-001 §12` & `SPEC-002 §22` (with `SPEC-003 §10`)**: Reconcile the `SPEC-004`–`SPEC-020` specification numbering and titles into one canonical index.
2. **`SPEC-002 FR-030`**: Clarify whether Service Registration is restricted to Administrator or permitted for Engineer as written in `UC-004`.
3. **`SPEC-002 §7.2` & `BR-013`**: Clarify whether `Cancelled` investigations are strictly terminal (matching `UC-013`) or explicitly resumable.
4. **`SPEC-002 §20` (`AC-012`)**: Align `AC-012` / `AIQ-008` (`P0`) with `UC-017` (`P1`).

---

## 6. Final Recommendation

**Approve with Changes.**  
`SPEC-003` is structurally sound and aligns well with `SPEC-001` and `SPEC-002` on core investigation, resilience, and human-in-the-loop principles. Addressing the High and Medium findings above (especially the `SPEC-004+` numbering alignment, missing Incident/Service lifecycle use cases, `UC-013`/`BR-013` reconciliation, and concrete SRS ID traceability) will make `SPEC-003` ready to anchor `SPEC-004` and subsequent design specifications.
