# Specification Review: SPEC-006 (Investigation Workflow and LangGraph Design)

| Field | Value |
|---|---|
| **Reviewed Document** | `SPEC-006: Investigation Workflow and LangGraph Design` (v1.0, `specs/spec6.md`; target path `docs/02-ai-engine/investigation-workflow.md`) |
| **Reference Documents** | `SPEC-001` (`specs/spec1.md` v1.1), `SPEC-002` (`specs/spec2.md` v1.1), `SPEC-003` (`specs/spec3.md` v1.1), `SPEC-004` (`specs/spec4.md` v1.1), `SPEC-005` (`specs/spec5.md` v1.1) |
| **Review Date** | 2026-12-08 |
| **Overall Assessment** | **Blocked** (requires resolving `CRIT-01`–`CRIT-03` before approval) |
| **Final Recommendation** | **Rework** (do not approve as-is) |

> [!NOTE]
> Repository path note: `AGENTS.md` and `SPECIFICATION_STATUS.md` were not present in the workspace root, and specifications are located in `specs/spec1.md`–`spec6.md` rather than `docs/00-overview/`, `docs/01-architecture/`, and `docs/02-ai-engine/`. No source specifications or application code were modified during this review.

---

## 1. Executive Summary

`SPEC-006` defines a comprehensive, safety-conscious LangGraph investigation design. Its core principles (`§3.3`), logical investigator separation (`§9`), evidence-vs-inference classification (`§10.2`), qualitative confidence handling (`§11.3`), prompt-injection defenses (`§19`), prohibited tool list (`§17.3`), and deterministic test-double requirement (`§18.2`) are well aligned with `SPEC-001`–`SPEC-003`.

However, the specification is currently **Blocked** by **three Critical issues** and **six Major issues** that create direct contradictions with `SPEC-005 v1.1` (`ADR-001`), `SPEC-002 §22`, and safe parallel LangGraph state execution:
1. **`CRIT-01` (Telemetry Ownership Contradiction):** `SPEC-006` mandates that Python must *never* connect directly to Grafana LGTM and must retrieve all telemetry through Go (`§2.1`, `§3`, `§17.2`, `WF-AC-016`), directly contradicting `SPEC-005 v1.1` (`ADR-001`: Python owns LGTM adapters) and `SPEC-004 v1.1 §4.5`.
2. **`CRIT-02` (Specification Numbering Split):** `SPEC-006` uses superseded `SPEC-007`–`SPEC-014` numbering (`§2.2`, `§26`) that conflicts with the canonical `SPEC-002 §22` / `SPEC-003 v1.1 §10` / `SPEC-004 v1.1 §19` / `SPEC-005 v1.1 §21` index (`SPEC-006` = Service Boundaries, `SPEC-011` = LangGraph Workflow).
3. **`CRIT-03` (Parallel State Race / Missing Reducers):** `§7.2` fans out 4 parallel investigators into `Evidence Aggregator` without defining LangGraph state reducers or atomic budget/error merge semantics (`§16.3`), risking `InvalidUpdateError` or lost updates.

---

## 2. Cross-Specification Consistency Findings

| Area | `SPEC-006` | `SPEC-002` / `SPEC-003` / `SPEC-004` / `SPEC-005` | Status |
|---|---|---|---|
| **Telemetry Retrieval** | Go-only (`§3.2`, `WF-AC-016`) | `SPEC-005 v1.1 ADR-001` & `SPEC-004 v1.1 §4.5`: Python-owned LGTM adapters | **Conflict (`CRIT-01`)** |
| **Spec Numbering** | `SPEC-007`–`SPEC-014` (`§2.2`, `§26`) | `SPEC-002 §22`–`SPEC-005 v1.1 §21`: `SPEC-006`–`SPEC-020` | **Conflict (`CRIT-02`)** |
| **Lifecycle Transitions** | Missing `Paused → Cancelled`, `Cancelled → Running`, `Reject` target (`§4.1`) | `SPEC-002 §7.2`, `BR-013`, `SPEC-003 v1.1 UC-012`–`014` | **Gap (`MAJ-01`)** |
| **Event Naming & Replay** | 18 informal names, no `sequence_id` (`§21.1–21.2`) | `SPEC-002 §11.2` (16 canonical types), `SPEC-004 v1.1 §4.14`, `SPEC-005 v1.1 ADR-003` | **Gap (`MAJ-05`)** |
| **RCA Report Sections** | 16 sections, omits `Review status` (`§14.1`) | `SPEC-002 §9.2`: 12 canonical sections incl. `Review status` | **Mismatch (`MIN-01`)** |
| **Budget Defaults** | 3 iters, 30 calls, 200 items, 8 KB (`§13.3`) | `src/config.py`: 5 iters, 20 calls, 100 items, 2000 chars | **Divergence (`MAJ-03`)** |

---

## 3. Critical Issues

### CRIT-01: Direct Contradiction with `SPEC-005 v1.1` (`ADR-001`) on Observability Telemetry Access
- **Affected Sections:** `SPEC-006 §2.1` (line 43), `§3` (lines 72, 78, 87–89), `§17.2` (line 835), `§24 WF-AC-016` (line 1139).
- **Reason:** `SPEC-006` prohibits Python from connecting to Grafana/Loki/Prometheus/Tempo and mandates Go internal APIs for all telemetry retrieval. However, `SPEC-005 v1.1` explicitly adopted **`ADR-001`**, assigning observability adapters (`src/providers/`) and evidence normalization to the **Python AI Engine** to avoid dual evidence schemas and circular `Go ↔ Python` HTTP coupling.
- **Impact:** Implementers face mutually exclusive architecture rules between `SPEC-005 v1.1` and `SPEC-006`.
- **Proposed Resolution:** Escalate for human decision: either update `SPEC-006 §2.1`, `§3`, `§17.2`, and `WF-AC-016` to align with `SPEC-005 v1.1 ADR-001` (Python-owned LGTM adapters with Go-owned config), or formally supersede `ADR-001` in `SPEC-005`.

### CRIT-02: Cross-Specification Numbering Contradiction (`SPEC-006`–`SPEC-020`)
- **Affected Sections:** `SPEC-006 §2.2` (lines 57–63), `§13.3` (line 659), `§23.3` (line 1118), `§26` (lines 1160–1171).
- **Reason:** `SPEC-006` references `SPEC-007`–`SPEC-014` with superseded titles (e.g., `SPEC-011` as Security, `SPEC-012` as Testing) that conflict with the canonical `SPEC-002 §22` / `SPEC-003 v1.1 §10` / `SPEC-004 v1.1 §19` / `SPEC-005 v1.1 §21` index (`SPEC-011` = LangGraph Workflow, `SPEC-016` = Security, `SPEC-017` = Testing & Evaluation).
- **Impact:** Downstream specs (`SPEC-007`+) and traceability matrices (`§25`) cannot resolve target documents unambiguously.
- **Proposed Resolution:** Align `SPEC-006 §2.2`, `§13.3`, `§23.3`, and `§26` with the canonical `SPEC-007`–`SPEC-020` index (and confirm via `SPECIFICATION_STATUS.md` whether `SPEC-006` intentionally replaces `SPEC-011` as the LangGraph Workflow spec).

### CRIT-03: Missing Parallel State Reducers & Concurrency-Safe Budget Semantics
- **Affected Sections:** `SPEC-006 §7.2` (lines 278–286), `§7.3` (lines 302–319), `§16.2`–`§16.3` (lines 780–805), `§28 WF-OD-001`.
- **Reason:** `§7.2` routes `Task Router` in parallel to 4 investigator nodes (`Log`, `Metrics`, `Trace`, `Deployment`) converging on `Evidence Aggregator`, while `§16.2` places mutable counters (`remaining iterations, tool calls, time and token budget`) and lists (`evidence references`, `source errors`) in graph state without defining merge/reducer semantics.
- **Impact:** In LangGraph, parallel branches updating the same state keys without `Annotated[..., reducer]` (or isolated task-result keys) fail with `InvalidUpdateError` or overwrite sibling investigators' evidence, errors, and budget consumption.
- **Proposed Resolution:** Specify in `§7.3` and `§16.3` that parallel investigator branches must either: (a) return isolated per-task outputs merged via append-only reducers (`operator.add`), with `Budget` tracked centrally outside parallel node writes (pre-allocated before fan-out), or (b) execute inside a single `gather_evidence` node using bounded `asyncio.gather`.

---

## 4. Major Issues

### MAJ-01: Lifecycle Transition Gaps & `Reject` / `Inconclusive` Ambiguities (`§4.1`, `§5.1`, `§15.2`)
- **Affected Sections:** `SPEC-006 §4.1` (lines 120–139), `§4.2` (line 143), `§5.1` (lines 173–179), `§15.1`–`§15.2` (lines 720–746).
- **Reason & Impact:**
  1. `§4.1` omits `Paused → Cancelled` (`SPEC-003 v1.1 UC-014`) and `Cancelled → Running` (explicit user resume per `SPEC-002 BR-013` and `SPEC-003 v1.1 UC-013`).
  2. `§5.1` (`S -->|Reject| U --> V[Await Explicit Action]`) and `§15.2` (`Reject`) have no corresponding transition in `§4.1` (does `Reject` stay in `Waiting for review` or transition to `Completed` with `review_status=rejected` as in `SPEC-003 v1.1 UC-012`?).
  3. `§4.1` lists `Running → Inconclusive`, while `§5.1` and `§15.1` route `Inconclusive Report` through `Interrupt for Human Review` (`Waiting for review`). It is unclear whether `Inconclusive` is entered before review, after `Accept` on an inconclusive report, or instead of `Waiting for review`.
- **Proposed Resolution:** Align `§4.1`, `§5.1`, and `§15.2` with `SPEC-002 §7.2` and `SPEC-003 v1.1 UC-012`–`UC-014`, explicitly defining the exact target status for `Accept`, `Reject`, `Accept Inconclusive`, `Paused → Cancelled`, and `Cancelled → Running`.

### MAJ-02: Unbounded Human Re-Investigation Loop & Budget Interaction (`§5.1`, `§13.3`, `§15.2`)
- **Affected Sections:** `SPEC-006 §5.1` (line 176), `§13.3` (lines 642–661), `§15.2` (lines 735–739).
- **Reason:** In `§5.1`, `Request More Evidence` loops directly back to `Investigation Planner (E)`, bypassing the `Iteration Budget Available? (N)` check. If the first pass exhausted `max_iterations=3` or `max_tool_calls=30`, `§13.3` does not define whether human-triggered re-investigation resets the per-run budget or enforces a separate `max_reinvestigations` cap.
- **Impact:** Either re-investigation immediately halts with zero new evidence (budget already 0) or allows unbounded repeated re-runs.
- **Proposed Resolution:** Define explicit budget-reset/extension rules for human-requested re-investigation in `§13.3` and `§15.2` (e.g., granting an additional bounded iteration/tool-call slice up to a configurable `max_review_cycles`).

### MAJ-03: Budget & Excerpt Size Defaults Conflict with Local LLM Context Limits & `AppConfig` (`§13.3`)
- **Affected Sections:** `SPEC-006 §13.3` (lines 646–660), `§16.1` (line 771).
- **Reason:** `§13.3` defaults `Maximum evidence items` to `200` and `Maximum individual evidence excerpt` to `8 KB` (`8,192` chars). `200 × 8 KB = 1.6 MB` (~400k tokens) in active graph state, which conflicts with `§10.4` / `§16.1` (compact checkpoints) and overwhelms local Ollama/LM Studio models. It also diverges from the current `ExecutionLimits` defaults (`max_evidence_items=100`, `max_snippet_chars=2000`, `max_duration_seconds=120s`).
- **Impact:** Bloated PostgreSQL checkpoints and context-window overflow on local models.
- **Proposed Resolution:** Lower default excerpt cap in `§13.3` (e.g., `2 KB` / `2000` chars) and active graph evidence cap (e.g., `100` items), or separate persisted `Evidence` size from prompt-injected excerpt size.

### MAJ-04: Input Validation Placement & Missing Zero-Service Incident Handling (`§5.1`, `§6.1`, `§7.2`)
- **Affected Sections:** `SPEC-006 §5.1` (line 155), `§6.1` (line 209), `§7.2` (line 274), `§20.1` (line 917).
- **Reason:** `§20.1` requires rejecting invalid input *before* graph execution, yet `§5.1` and `§7.2` place `Input Validation` inside the graph. Additionally, `§6.1` requires service identifiers without handling zero-service unassociated incidents (`SPEC-002 FR-015`, `SPEC-003 v1.1 UC-005`/`UC-006`, `SPEC-004 v1.1 §4.3`).
- **Impact:** Invalid requests could create orphaned graph checkpoints, and zero-service incidents would be rejected.
- **Proposed Resolution:** Clarify that pre-graph API/schema validation rejects malformed requests before creating checkpoints, and add explicit handling for `affected_services=[]` (recording limited scope in plan/report).

### MAJ-05: Missing Secret/PII Redaction Rule, Canonical Event Types, & State Fields (`§16.2`, `§19`, `§21.1–21.2`)
- **Affected Sections:** `SPEC-006 §16.2` (lines 780–795), `§19` (line 905), `§21.1`–`§21.2` (lines 986–1020), `§22.1` (line 1035).
- **Reason & Impact:**
  1. `§19` omits explicit **secret/PII redaction at evidence normalization** (`SPEC-002 SR-009`, `SPEC-003 v1.1 UC-BR-014`) before persisting `payload_snapshot` or prompting LLMs.
  2. `§21.1` uses 18 informal event descriptions omitting `investigation_created` and `investigation_queued` from `SPEC-002 §11.2`, and `§21.2` omits monotonic `sequence_id` for SSE `Last-Event-ID` replay (`SPEC-004 v1.1 §4.14`, `SPEC-005 v1.1 ADR-003`).
  3. `§16.2` omits `iteration_history` (`SPEC-002 FR-112`) and `model_usage` (`SPEC-002 FR-146`, `SPEC-006 §22.1`).
- **Proposed Resolution:** Add redaction at ingestion in `§10.1`/`§19`, align `§21.1`–`§21.2` with `SPEC-002 §11.2` + `sequence_id`, and add `iteration_history` and `model_usage` to `§16.2`.

### MAJ-06: `WF-AC` Acceptance Criteria Lack Measurable Assertions & Missing Scenarios (`§24`)
- **Affected Sections:** `SPEC-006 §24` (lines 1120–1146).
- **Reason:** `WF-AC-001`–`WF-AC-022` lack concrete pass/fail thresholds (e.g., `WF-AC-003` does not verify `<= max_concurrent_tasks`; `WF-AC-013` does not cover corrupt/missing checkpoint reconciliation per `SPEC-004 v1.1 §15` and `SPEC-005 v1.1 §14.3`).
- **Proposed Resolution:** Add measurable assertions to `WF-AC-*` and add criteria for corrupt-checkpoint reconciliation, prompt/evidence secret redaction, and zero-service incidents.

---

## 5. Minor Issues & Ambiguous Requirements

- **`MIN-01` (`§14.1` vs. `SPEC-002 §9.2` Report Structure):** `§14.1` lists 16 report items and omits `Review status`, whereas `SPEC-002 §9.2` defines 12 canonical sections including `Review status`. Add an explicit mapping between `§14.1` and `SPEC-002 §9.2`.
- **`MIN-02` (`§11.3` vs. `§12.2` Confidence & Outcome Labels):** Clarify how `confidence_label` (`low`/`medium`/`high` in `§11.3`) relates to `evaluation outcome` (`Supported`/`Partially supported`/`Contradicted`/`Unverified`/`Insufficient evidence` in `§12.2`).
- **`MIN-03` (`§13.3` & `§16.5` Local LLM Latency):** With 3 iterations and multiple LLM stages, local Ollama/LM Studio models may exceed short wall-clock timeouts. Clarify which of the 18 logical nodes in `§7.1` are deterministic Python vs. LLM calls.
- **`MIN-04` (`§20.4` Corrupt Checkpoint Reconciliation):** Explicitly reference `SPEC-004 v1.1 §15` (transitioning `Running`/`Queued` investigations with missing/corrupt checkpoints to `Failed` or `Paused` with an audit/event record).
- **`INFO-01` (`§7.1` Node Granularity):** The 18 logical responsibilities in `§7.1` should be grouped into ~5–7 coarse-grained LangGraph nodes in implementation to minimize per-step checkpoint serialization overhead.

---

## 6. Unresolved Architectural Decisions Requiring Human Approval

1. **Telemetry Ownership (`CRIT-01`):** Confirm whether `SPEC-006` should be updated to match `SPEC-005 v1.1 ADR-001` (Python owns LGTM adapters) or whether `ADR-001` should be reversed to a Go telemetry gateway.
2. **Specification Numbering (`CRIT-02`):** Confirm the canonical specification IDs (`SPEC-006`–`SPEC-020`) across `SPEC-002 §22` and `SPEC-006 §26`.
3. **Review & Inconclusive State Machine (`MAJ-01`, `MAJ-02`):** Confirm exact transitions for `Inconclusive` vs. `Waiting for review`, `Reject`, `Cancelled → Running`, and human-requested re-investigation budget limits.
4. **Parallel Fan-Out Mechanism (`CRIT-03`, `WF-OD-001`):** Confirm reducer-based parallel LangGraph branches vs. bounded `asyncio.gather` inside a single evidence-gathering node.

---

## 7. Final Approval Recommendation

**Blocked — Do Not Approve (`Rework` required).**  
`SPEC-006` must resolve `CRIT-01` (`ADR-001` telemetry ownership), `CRIT-02` (canonical `SPEC-007`–`SPEC-020` numbering), `CRIT-03` (parallel state reducers / budget concurrency), and `MAJ-01`–`MAJ-06` before it can serve as the authoritative implementation reference.
