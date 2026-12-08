# Specification Review: SPEC-007 (Evidence, Hypothesis and RCA Data Contracts)

| Field | Value |
|---|---|
| **Reviewed Document** | `SPEC-007: Evidence, Hypothesis and RCA Data Contracts` (v1.0, `specs/spec7.md`; target path `docs/02-ai-engine/data-contracts.md`) |
| **Reference Documents** | `SPEC-001` (`v1.1`), `SPEC-002` (`v1.1`), `SPEC-003` (`v1.1`), `SPEC-004` (`v1.1`), `SPEC-005` (`v1.1`), `SPEC-006` (`v1.1`) |
| **Review Date** | 2026-12-08 |
| **Overall Assessment** | **Blocked** (requires resolving `CRIT-01`–`CRIT-03` before approval) |
| **Final Recommendation** | **Rework** (do not approve as-is) |

> [!NOTE]
> Repository path note: `AGENTS.md` and `SPECIFICATION_STATUS.md` were not present in the workspace root, and specifications are located in `specs/spec1.md`–`spec7.md` rather than `docs/00-overview/`, `docs/01-architecture/`, and `docs/02-ai-engine/`. No source specifications, JSON Schemas, Go/Python models, or migrations were modified or generated during this review.

---

## 1. Executive Summary

`SPEC-007` provides a thorough, well-organized contract specification covering Evidence, Retrieval Results, Investigator Results, Aggregation, Hypotheses, Evaluations, Missing-Evidence Gaps, 12+ section RCA Reports, Human Reviews, Investigation Summaries, Referential Integrity, JSON Schema Draft 2020-12 organization, and Cross-Language Compatibility.

Its strongest elements are:
- Explicit separation of `observed` vs. `derived` evidence, `hypothesis`, and `recommendation` (`§3.3`, `§5.3`, `§12.5`).
- Clear distinction between `empty` (successful query returning 0 records) and `failed` / `unavailable` (`§6.2`, `§11.5`).
- Immutable report versioning (`§12.7`) and semantic `schemaVersion` evolution rules (`§19`).

However, `SPEC-007` is currently **Blocked** by **three Critical findings** and **six Major findings**:
1. **`CRIT-01` (Specification Numbering Contradiction):** `§20.3` and `§24` use the superseded `SPEC-009`–`SPEC-014` numbering instead of the canonical `SPEC-002 §22`–`SPEC-006 v1.1 §26` index (`SPEC-007`–`SPEC-020`).
2. **`CRIT-02` (`camelCase` + Strict `UUID` vs. Existing `snake_case` + String IDs):** `§4.1` mandates `camelCase` JSON properties and strict UUIDs, conflicting with the existing Python FastAPI/Pydantic v2 contracts (`src/schemas/*.py` using `snake_case` and prefixed IDs) without defining an internal-vs-external serialization boundary.
3. **`CRIT-03` (Ownership Contradiction & Missing Bounded Excerpt):** `§14.2` states Go governs the authoritative investigation lifecycle (contradicting `SPEC-004 §3.2` and `SPEC-005 v1.1 §7.2` where Python owns `Investigation`), and `§5.5` omits a bounded `snippet`/`excerpt` field needed by LangGraph and UI without fetching external payload storage.

---

## 2. Cross-Specification Consistency Findings

| Area | `SPEC-007` | `SPEC-002`–`SPEC-006` (`v1.1`) & Codebase | Status |
|---|---|---|---|
| **Spec Numbering** | `SPEC-009`–`SPEC-014` (`§20.3`, `§24`) | Canonical `SPEC-002 §22`–`SPEC-006 v1.1 §26` (`SPEC-007`–`SPEC-020`) | **Conflict (`CRIT-01`)** |
| **Naming & IDs** | `camelCase` + `UUID` (`§4.1`) | `src/schemas/*.py` uses `snake_case` + prefixed string IDs | **Conflict (`CRIT-02`)** |
| **Investigation Ownership** | *"governed by SPEC-002 and the Go backend"* (`§14.2`) | `SPEC-004 §3.2` & `SPEC-005 v1.1 §7.2`: Python owns `Investigation` | **Conflict (`CRIT-03`)** |
| **Evidence Types** | `service_dependency`, `derived`, `other` (`§5.2`) | `SPEC-002 §6.2` & `SPEC-004 v1.1 §4.7`: `service_health`, `investigation_observation` | **Mismatch (`MAJ-02`)** |
| **RCA Report Fields** | Omits `incidentTimeline`; conflates `status` & `reviewStatus` (`§12.2`, `§12.4`) | `SPEC-002 §9.2` requires timeline & review status separately | **Gap (`MAJ-04`)** |
| **Confidence Model** | Qualitative `low\|medium\|high\|undetermined` (`§9.5`) | `src/schemas/investigation.py`: `confidence: float` + `confidence_rationale` | **Divergence (`MAJ-03`)** |

---

## 3. Critical Findings

### CRIT-01: Cross-Specification Numbering Contradiction (`§20.3`, `§24`)
- **Affected Sections:** `SPEC-007 §20.3` (line 1315), `§24` (lines 1420–1430).
- **Explanation:** `SPEC-007` references `SPEC-009` (UI/UX), `SPEC-010` (Observability), `SPEC-011` (Security), `SPEC-012` (Testing), and `SPEC-013` (Deployment), conflicting with the canonical `SPEC-002 §22`–`SPEC-006 v1.1 §26` index (`SPEC-013` = Observability, `SPEC-014` = Frontend UX, `SPEC-015` = Infrastructure/Podman, `SPEC-016` = Security, `SPEC-017` = Testing & Evaluation).
- **Potential Impact:** Broken cross-references across downstream API, Security, and Testing specifications.
- **Recommended Correction:** Align `§20.3` and `§24` with the canonical `SPEC-008`–`SPEC-020` index (and note `SPEC-007`'s relationship to `SPEC-004` / `SPEC-012` in `SPEC-002 §22`).

### CRIT-02: `camelCase` + Strict `UUID` Convention Conflicts with Existing Python Contracts (`§4.1`, `§18`)
- **Affected Sections:** `SPEC-007 §4.1` (lines 125–129), `§4.4` (lines 159–170), `§18.2`–`§18.3` (lines 1184–1209).
- **Explanation:** `§4.1` mandates `camelCase` JSON property names and strict `UUID` identifiers across all contracts, whereas the implemented Python FastAPI/Pydantic v2 contracts (`src/schemas/*.py`) use `snake_case` and prefixed string IDs (`inv-...`, `loki-...`, `hyp-...`). `SPEC-007` does not clarify whether `camelCase` applies only at the public `SPEC-008` API boundary (e.g., via Pydantic `alias_generator=to_camel`) or also to internal Python/LangGraph JSON.
- **Potential Impact:** Rejecting `snake_case` or prefixed IDs in Draft 2020-12 schemas would break existing Python endpoints and tests (`120/120` passing).
- **Recommended Correction:** Escalate for decision: either (a) scope `camelCase` strictly to external/Go JSON contracts (`SPEC-008`) with Pydantic `populate_by_name=True` + `to_camel` aliases, or (b) standardize on `snake_case` across Python and Go JSON, and clarify whether prefixed deterministic IDs (e.g., content-hashed evidence IDs) are allowed alongside UUIDs.

### CRIT-03: Investigation Lifecycle Ownership Contradiction & Missing Bounded Excerpt (`§14.2`, `§5.5`)
- **Affected Sections:** `SPEC-007 §14.2` (line 999), `§5.5` (lines 234–283).
- **Explanation:**
  1. `§14.2` states *"The authoritative investigation lifecycle remains governed by SPEC-002 and the Go backend"*, contradicting `SPEC-004 §3.2` and `SPEC-005 v1.1 §7.2` (which assign authoritative ownership of `Investigation` to the **Python AI Engine**, while Go owns `Incident` and `InvestigationDispatch`).
  2. `§5.5` (`Evidence`) replaces any bounded excerpt/snippet with `payloadReference` only, omitting the bounded `snippet` / `payload_snapshot` (`<= 2000` chars) required by `SPEC-004 v1.1 §4.7` and `SPEC-006 v1.1 §10.4` for LLM prompting and UI display without extra payload-store round-trips.
- **Potential Impact:** Conflicting lifecycle authority between Go and Python, and unnecessary payload-store lookups for every evidence excerpt.
- **Recommended Correction:** Correct `§14.2` line 999 to state Python owns the authoritative `Investigation` lifecycle (while Go owns `Incident` and `InvestigationDispatch`), and add an optional bounded `snippet` / `excerpt` field (`maxLength: 2000`) to `§5.5`.

---

## 4. Major Findings

### MAJ-01: Missing Schemas in `§17` (`InvestigationPlan`, `TimelineEvent`, `IterationRecord`, `ModelUsage`, `AuditEvent`, `Evaluation`)
- **Affected Sections:** `SPEC-007 §2.1`, `§17` (lines 1087–1133).
- **Explanation:** `§17` omits JSON Schemas for `InvestigationPlan` (`SPEC-006 §8.2`), `TimelineEvent` (`SPEC-002 §9.2`), `IterationRecord` and `ModelUsage` (`SPEC-004 v1.1 §4.15`), `AuditEvent` (`SPEC-004 v1.1 §4.13`), and `EvaluationScenario`/`EvaluationResult` (`SPEC-004 v1.1 §4.16`).
- **Recommended Correction:** Add schemas for these contracts under `contracts/schemas/investigation/` and `contracts/schemas/evaluation/` (or explicitly document which spec owns each).

### MAJ-02: `Evidence` Contract Gaps (`§5.2`–`§5.5`, `§5.7`)
- **Affected Sections:** `SPEC-007 §5.2`–`§5.5` (lines 193–285), `§5.7` (line 322).
- **Explanation:**
  1. `§5.2` omits `service_health` and `investigation_observation` defined in `SPEC-002 §6.2` and `SPEC-004 v1.1 §4.7`.
  2. `§5.4` defines `Evidence.status` (`available | partial | invalid | unavailable | expired`), but `status` is absent from the `§5.5` canonical JSON example.
  3. `§5.7` lacks an explicit `timestampAvailable: boolean` field required by `SPEC-002 FR-073` and `SPEC-004 v1.1 §4.7`.
- **Recommended Correction:** Add `status` and `timestampAvailable` to `§5.5`, and align `§5.2` evidence types with `SPEC-002 §6.2`.

### MAJ-03: Circular `Hypothesis <-> MissingEvidence` References & Confidence Alignment (`§9.2`–`§9.5`, `§11.3`)
- **Affected Sections:** `SPEC-007 §9.2`–`§9.5` (lines 542–617), `§11.3` (lines 702–722).
- **Explanation:** `Hypothesis.missingEvidenceIds` (`§9.3`) references `MissingEvidence.gapId`, while `MissingEvidence.relatedHypothesisIds` (`§11.3`) references `Hypothesis.hypothesisId`. Requiring both at creation creates a circular dependency. Additionally, `§9.2` prose mentions `superseded` hypotheses without including `superseded` in the `§9.2` status table, and `§9.5` qualitative confidence (`low|medium|high|undetermined`) needs an explicit migration note from `src/schemas/investigation.py`'s `float` confidence.
- **Recommended Correction:** Make `MissingEvidence.relatedHypothesisIds` optional on creation (or link from `Hypothesis` → `gapId` only), add `superseded` to `§9.2`, and document confidence mapping in `§9.5`.

### MAJ-04: `RCAReport` Missing Timeline & Conflating `status` with `reviewStatus` (`§12.2`, `§12.4`)
- **Affected Sections:** `SPEC-007 §12.2` (lines 752–760), `§12.4` (lines 772–851).
- **Explanation:** `§12.4` omits `incidentTimeline` (`SPEC-002 §9.2` item 3) and combines report publication/inconclusive state with human review state in a single `status` field (`draft | ready_for_review | accepted | rejected | superseded | inconclusive`). An `inconclusive` report that is `accepted` by a human cannot represent both states in one enum. `investigationMetadata` also omits `modelUsage` and `reviewCyclesUsed`.
- **Recommended Correction:** Add `incidentTimeline` to `§12.4`, separate `reviewStatus` (`pending_review | accepted | rejected | needs_more_investigation`) from `outcome` (`identified | probable | inconclusive | multiple_causes`) and `superseded: boolean`, and add `modelUsage` / `reviewCyclesUsed` to `investigationMetadata`.

### MAJ-05: Draft 2020-12 `null` Handling & Bounded Extension Object Gaps (`§4.3`, `§14.2`, `§17.1`, `§18`)
- **Affected Sections:** `SPEC-007 §4.3` (lines 147–154), `§14.2` (line 992), `§17.1` (lines 1135–1150).
- **Explanation:**
  1. `§14.2` example uses `"completedAt": null` without specifying `["string", "null"]` nullable typing rules for Draft 2020-12 and Go struct pointer/nullable decoding.
  2. `§17.1` requires rejecting unexpected properties (`additionalProperties: false`) and using an extension object where needed, yet never defines the shared extension/attributes schema bounds (`maxProperties`, key/value `maxLength`) or `$id` base URI pattern.
- **Recommended Correction:** Define a canonical `$id` URI prefix, explicit `["string", "null"]` vs. omitted-optional rules in `§4.3`/`§17.1`, and a shared bounded `attributes`/`extensions` schema in `contracts/schemas/common/`.

### MAJ-06: `DC-AC` Acceptance Criteria Lack Measurable Thresholds (`§22`)
- **Affected Sections:** `SPEC-007 §22` (lines 1373–1399).
- **Explanation:** Criteria like `DC-AC-017` (cross-language fixtures), `DC-AC-019` (redaction), and `DC-AC-021` (size limits) lack concrete pass/fail thresholds and explicit reference to shared fixture paths.
- **Recommended Correction:** Add measurable conditions (e.g., max snippet chars `2000`, `additionalProperties: false` rejection tests, zero plaintext `Bearer`/`api_key` in serialized examples).

---

## 5. Minor Issues & Ambiguous Contract Fields

- **`MIN-01` (`§6.2` vs. `§7.3` Status Naming):** `EvidenceRetrievalResult` uses `success`, while `InvestigatorResult` uses `completed`. Align or document the distinction.
- **`MIN-02` (`§13.2` Missing `idempotencyKey`):** `§13.3` mandates duplicate review prevention via idempotency, but `§13.2` (`HumanReview`) omits `idempotencyKey` (already present in `src/schemas/incident.py`).
- **`MIN-03` (`§5.5` Optional `service` for Zero-Service Incidents):** Clarify that `Evidence.service` may be omitted/null when an incident has zero associated services (`SPEC-003 v1.1 UC-005`).
- **`MIN-04` (`§15` `INVESTIGATION_TASK` vs. `SPEC-004`):** Clarify how `INVESTIGATION_TASK` in `§15` maps to `InvestigationIteration` and `ToolExecution` in `SPEC-004 v1.1`.
- **`MIN-05` (`§20.2` Redaction Flag):** Add `redacted: boolean` (or `redactionApplied`) on `Evidence` (`§5.5`) so redacted payloads are explicitly marked.

---

## 6. Unresolved Decisions Requiring Human Approval

1. **JSON Naming & ID Format (`CRIT-02`):** Confirm whether `SPEC-007` JSON Schemas use `snake_case` (matching existing `src/schemas/*.py`) or `camelCase` at the `SPEC-008` external boundary only, and whether prefixed string IDs are permitted alongside UUIDs.
2. **Specification Numbering (`CRIT-01`):** Confirm aligning `§20.3` and `§24` with the canonical `SPEC-008`–`SPEC-020` index.
3. **Evidence Excerpt & Report `reviewStatus` Separation (`CRIT-03`, `MAJ-04`):** Confirm adding bounded `snippet` to `Evidence` (`§5.5`), fixing `Investigation` ownership in `§14.2`, and separating `RCAReport.reviewStatus` from `status`/`outcome`.

---

## 7. Final Approval Recommendation

**Blocked — Do Not Approve (`Rework` required).**  
`SPEC-007` should not be approved or used to generate JSON Schema files until `CRIT-01` (canonical spec numbering), `CRIT-02` (`camelCase`/`UUID` vs. existing Python `snake_case`/string IDs), `CRIT-03` (`Investigation` ownership in `§14.2` + bounded `snippet`), and `MAJ-01`–`MAJ-06` are resolved.
