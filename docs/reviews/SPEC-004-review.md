# Specification Review: SPEC-004 (Domain Model and Data Architecture)

| Metadata | Value |
|---|---|
| **Reviewed Document** | `SPEC-004: Domain Model and Data Architecture` (v1.0, located at `specs/spec4.md`; target path `docs/01-architecture/domain-model.md`) |
| **Reference Documents** | `SPEC-001` (`specs/spec1.md`), `SPEC-002` (`specs/spec2.md` v1.1), `SPEC-003` (`specs/spec3.md` v1.1) |
| **Review Date** | 2026-12-07 |
| **Recommendation** | **Approve with Changes** |

> [!NOTE]
> Repository path note: `AGENTS.md` was not present in the workspace root, and the source specifications are located in `specs/spec1.md`–`spec4.md` rather than `docs/00-overview/` and `docs/01-architecture/`. No source specifications, SQL migrations, or application code were modified or generated during this review.

---

## 1. Overall Assessment

`SPEC-004` establishes a well-structured logical data architecture for SentinelAI. Its strongest contributions are:
- **Single-ownership schema separation** (`sentinel_app` owned by Go, `sentinel_ai` and `sentinel_checkpoints` owned by Python) with explicit least-privilege database roles and no cross-schema foreign keys (`§3`, `§7`).
- **Clear separation of domain data vs. AI workflow execution state** (`§2.2`, `§3.3`, `§10`), ensuring LangGraph checkpoints are used strictly for execution recovery and never treated as canonical domain records.
- **Bounded, provenance-preserving evidence handling** (`§2.6`, `§4.7`, `§9`), distinguishing raw observations, normalized evidence, and AI summaries while preventing indiscriminate copying of large telemetry payloads.
- **Durable cross-service dispatch** via a transactional outbox (`§8.3`) and explicit idempotency rules (`§11.2`).

**Key Gaps Requiring Resolution:**
1. **Missing domain entities** explicitly required by `SPEC-002` and `SPEC-003`: `AuditEvent`, `InvestigationEvent`, `IterationRecord`, `ModelUsage`, and `EvaluationScenario`/`EvaluationResult`, plus a missing entity definition for `InvestigationDispatch` (referenced in `§3.1`, `§7.1`, `§8.3` but omitted from `§4` and `§5.1`).
2. **Unresolved Go → Python secret/configuration delivery** for `ProviderConfiguration` (`§4.5` Go-owned vs. `§3.2`/`§4.12` Python execution).
3. **Missing attributes** on `Service`, `Incident`, `Investigation`, `Evidence`, and `RCAReport` compared to `SPEC-002` (`FR-022`, `FR-037`, `FR-073`, `FR-078`, `FR-112`, `FR-146`, `§9.2`).
4. **Subsequent specification numbering mismatch** in `§19` (`SPEC-005`–`SPEC-012`) vs. the canonical index in `SPEC-002 §22` / `SPEC-003 v1.1 §10` (`SPEC-004`–`SPEC-020`).

---

## 2. Findings Grouped by Severity

### Critical Findings

*None.* The core ownership model, PostgreSQL schema isolation, and bounded-evidence principles are sound.

---

### High Findings

#### H-01: Missing `AuditEvent` Entity (`SPEC-002 §17.1`, `FR-176`, `SR-010`)
- **Affected Sections:** `SPEC-004 §3.1`, `§3.2`, `§4`, `§5.1`, `§7.1`, `§12`.
- **Why It Matters:** `SPEC-002 §17.1` explicitly lists *"Audit events"* as required persistent domain data, `FR-176` / `SR-010` mandate auditable review and sensitive actions, and `SPEC-003 v1.1` (`UC-004`, `UC-012`, `UC-014`, `UC-018`) requires audit trails for service changes, incident transitions, cancellations, and reviews. `SPEC-004` has `Application Event` in `sentinel_app` (`§3.1`, `§7.1`), but does not define an immutable `AuditEvent` entity (or specify whether `Application Event` serves as the audit log and how Python-owned review/cancellation audits are recorded).
- **Proposed Correction:** Define an immutable `AuditEvent` entity (or split `sentinel_app.audit_events` for Go-owned actions and `sentinel_ai.audit_events` / unified contract for Python-owned review/investigation actions) in `§3`, `§4`, `§5.1`, `§7.1`, and `§12`.

#### H-02: Missing `InvestigationEvent`, `IterationRecord`, and `ModelUsage` Entities (`SPEC-002 FR-112`, `FR-146`, `FR-180–FR-186`)
- **Affected Sections:** `SPEC-004 §3.2`, `§4.6`, `§4.12`, `§5.1`, `§7.1`.
- **Why It Matters:**
  - `SPEC-002 §11.1–11.2` (`FR-180`–`FR-186`, `ERR-014`) and `SPEC-003 UC-008` define 16 canonical investigation events and require reconnection/recovery of missed events. `SPEC-004` includes `Application Event` in `sentinel_app`, but omits `InvestigationEvent` from `sentinel_ai`.
  - `SPEC-002 FR-112` (*"The investigation MUST record iteration history"*) and `FR-146` / `AIQ-010` (*"track model usage"*) are mandatory `P0` requirements with no corresponding entity or attributes in `§4.6` or `§4.12`.
- **Proposed Correction:** Add `InvestigationEvent` (with `sequence_id` for SSE replay) and `InvestigationIteration` / `ModelUsage` (as entities or structured sub-records of `Investigation`) in `§3.2`, `§4`, `§5.1`, and `§7.1`.

#### H-03: Missing Synthetic Evaluation Entities (`SPEC-002 AIQ-008`, `AIQ-009`, `AC-012`; `SPEC-003 UC-017`)
- **Affected Sections:** `SPEC-004 §3.2`, `§4`, `§5.1`, `§7.1`.
- **Why It Matters:** `SPEC-002 §19–20` (`AIQ-008`, `AIQ-009`, `AC-012`) and `SPEC-003 v1.1 UC-017` (`P0`) require persisting evaluation results and comparing metrics across model and workflow versions while keeping ground truth separate from AI conclusions. `SPEC-004` has no entity or schema table for synthetic scenarios or evaluation runs.
- **Proposed Correction:** Add `EvaluationScenario` / `EvaluationRun` (or `EvaluationResult`) to `§3.2`, `§4`, `§5.1`, and `§7.1` (under `sentinel_ai` or a dedicated evaluation boundary), explicitly separating ground-truth definitions from AI-generated RCA reports.

#### H-04: Unresolved Go → Python Secret & Configuration Delivery for `ProviderConfiguration`
- **Affected Sections:** `SPEC-004 §3.1`, `§3.2`, `§4.5`, `§7.2`, `§8.3`, `§13`.
- **Why It Matters:** Go owns `ProviderConfiguration` (`§4.5`, covering both observability and AI model providers), while Python executes `Investigation` and `ToolExecution` (`§3.2`, `§4.12`). `SPEC-004 §7.2` forbids Python from accessing `sentinel_app`, and `§10.3` / `§13` forbid storing credentials in AI checkpoints or plaintext domain records. However, `SPEC-004` does not specify how Python receives provider endpoints and credentials (e.g., via `secret_reference` resolved at runtime from environment/secrets store, or secure internal contract during `InvestigationDispatch`).
- **Proposed Correction:** Explicitly define in `§4.5` and `§8` how `secret_reference` is resolved by Python at runtime without persisting plaintext secrets in `InvestigationDispatch`, `Investigation`, or `sentinel_checkpoints`.

#### H-05: Subsequent Specification Numbering Conflict (`§19` vs. `SPEC-002 §22` & `SPEC-003 v1.1 §10`)
- **Affected Sections:** `SPEC-004 §19` (lines 1094–1106); `SPEC-002 §22`; `SPEC-003 v1.1 §10`.
- **Why It Matters:** `SPEC-004 §19` still uses the superseded `SPEC-005`–`SPEC-012` numbering (e.g., `SPEC-006: Investigation Workflow`, `SPEC-009: UI/UX`, `SPEC-011: Security`) instead of the canonical `SPEC-002 §22` / `SPEC-003 v1.1 §10` index (`SPEC-011: LangGraph Investigation Workflow`, `SPEC-014: Frontend UX`, `SPEC-016: Security`).
- **Proposed Correction:** Update `SPEC-004 §19` to match the canonical `SPEC-002 §22` specification numbering and titles.

---

### Medium Findings

#### M-01: `InvestigationDispatch` Missing from `§4` Entity Definitions and `§5.1` ER Diagram
- **Affected Sections:** `SPEC-004 §3.1`, `§4`, `§5.1`, `§7.1`, `§8.3`, `§14`.
- **Why It Matters:** `InvestigationDispatch` is central to the durable outbox architecture (`§8.3`) and indexing (`§14`), yet it has no attribute table, lifecycle states (`pending`, `dispatched`, `acknowledged`, `failed`), retry/idempotency key specification in `§4`, and is absent from `§5.1`.
- **Proposed Correction:** Add `§4.x Investigation Dispatch` with attributes (`id`, `incident_id`, `investigation_id`, `idempotency_key`, `status`, `attempt_count`, `next_retry_at`, `last_error`, `created_at`, `updated_at`) and add it to the `§5.1` ER diagram.

#### M-02: Missing `SPEC-002` / `SPEC-003` Attributes on Core Entities (`§4.1`, `§4.2`, `§4.6`, `§4.7`, `§4.10`)
- **Affected Sections:** `SPEC-004 §4.1` (`Service`), `§4.2` (`Incident`), `§4.6` (`Investigation`), `§4.7` (`Evidence`), `§4.10` (`RCA Report`).
- **Why It Matters:** Several `P0`/`P1` attributes required by `SPEC-002` and `SPEC-003` are missing from `§4` attribute tables:
  - `Service` (`§4.1`): Missing `service_type` and `active` (`SPEC-002 FR-037`, `UC-004`).
  - `Incident` (`§4.2`): Missing `tags` (`FR-022`), and `§4.3` should clarify that zero `INCIDENT_SERVICE` rows are permitted for unassociated incidents (`UC-005`).
  - `Investigation` (`§4.6`): Missing `current_step`, `iteration`, and `plan` / `checkpoint_thread_id` (`SPEC-002 §17.2`, `FR-112`).
  - `Evidence` (`§4.7`): Missing `timestamp_available` (`FR-073`) and `content_origin` / `is_observed` (`FR-078`, even though `§4.7` rule 3 requires it). Also `§4.7` lists `"Service dependency evidence"` whereas `SPEC-002 §6.2` defines `"Service health evidence"` and `"Investigation observation"`.
  - `RCA Report` (`§4.10`): Missing `contradicting_evidence_ids`, `alternative_hypotheses`, `confidence_assessment`, `missing_information`, and `review_status` (`SPEC-002 §9.2` 12-section structure).
- **Proposed Correction:** Add the missing attributes to `§4` and align `§4.7` evidence types with `SPEC-002 §6.2`.

#### M-03: Missing Cross-Service Command Ownership for `Cancel` and `Review` (`§3`, `§8`)
- **Affected Sections:** `SPEC-004 §3.1`, `§3.2`, `§8.4`, `§11.2`.
- **Why It Matters:** Go owns public APIs (`§3.1`) while Python owns `Investigation` and `Review` (`§3.2`). `SPEC-004` defines durable outbox dispatch for *starting* an investigation (`§8.3`), but does not specify how `Cancel` (`UC-014`) or `Review` (`UC-012`) requests are durably/idempotently routed from Go to Python, nor how `Review` idempotency (`§11.2`) prevents duplicate review records on retry (e.g., client-supplied idempotency key or `(report_id, report_version, reviewer_reference, decision)` semantics).
- **Proposed Correction:** Document Go → Python command routing for `Cancel` and `Review` in `§8.4` and define the concrete idempotency key/constraint for `Review` submission in `§11.2`.

#### M-04: `sentinel_checkpoints` Role Assignment Missing in `§7.2`
- **Affected Sections:** `SPEC-004 §7.1`, `§7.2` (lines 730–745).
- **Why It Matters:** `§7.1` defines three schemas (`sentinel_app`, `sentinel_ai`, `sentinel_checkpoints`), but `§7.2` only defines roles for `sentinel_app` and `sentinel_ai`. It is unspecified whether `sentinel_ai_owner` / `sentinel_ai_runtime` also own and write to `sentinel_checkpoints` or whether dedicated checkpoint permissions apply.
- **Proposed Correction:** Explicitly assign `sentinel_checkpoints` ownership to `sentinel_ai_owner` (or a dedicated checkpoint migration role) and runtime read/write access to `sentinel_ai_runtime` in `§7.2`.

#### M-05: ER Diagram vs. Entity Definition Inconsistencies (`§4` vs. `§5.1`)
- **Affected Sections:** `SPEC-004 §4.3`, `§4.11`, `§5.1` (lines 525–623).
- **Why It Matters:**
  - `INCIDENT_SERVICE` (`§5.1`, lines 559–562) lacks primary/foreign key annotations (`PK`/`FK`) and omits `association_type` and `created_at` listed in `§4.3`.
  - `REVIEW` (`§5.1`, lines 610–615) omits `investigation_id` listed in `§4.11`.
  - `EVIDENCE` (`§5.1`) omits `service_id` listed in `§4.7`.
- **Proposed Correction:** Align `§5.1` ER diagram attributes and PK/FK markers with `§4`.

#### M-06: Premature Physical Column Types in Logical ER Diagram (`§1` vs. `§5.1`, `§7.3`)
- **Affected Sections:** `SPEC-004 §1` (line 35), `§5.1` (lines 543–622), `§7.3` (lines 746–758).
- **Why It Matters:** `§1` states column-level implementation details are deferred, yet `§5.1` specifies PostgreSQL-specific `uuid` and `jsonb` types, and `§7.3` mandates `pgx with sqlc` and `SQLAlchemy` + `Alembic`. While `§7.3` is framed as an architectural default subject to ADR, `§5.1` should use logical types or note that physical column types belong to `SPEC-007` (Data Architecture / DDL).
- **Proposed Correction:** Note in `§5.1` that `uuid`/`jsonb` are illustrative PostgreSQL target types, and keep `§7.3` explicitly scoped as ADR-overridable defaults.

---

### Low Findings

#### L-01: Domain-vs-Checkpoint Reconciliation Rule on Restore (`§15`)
- **Affected Sections:** `SPEC-004 §15` (lines 1032–1035).
- **Why It Matters:** `§15` rightly states the system must identify investigations whose checkpoint or domain metadata is missing or inconsistent after backup restore, but does not state the expected reconciliation outcome (e.g., transitioning an orphaned `Running` investigation with a missing/corrupt checkpoint to `Paused` or `Failed` rather than silently hanging).
- **Proposed Correction:** Add a reconciliation rule in `§15` specifying that orphaned `Running`/`Queued` investigations without valid checkpoints transition to `Failed` (or `Paused` if retryable) with an observable diagnostic.

#### L-02: Acceptance Criteria Verifiability (`§17` `DM-AC-001`–`DM-AC-016`)
- **Affected Sections:** `SPEC-004 §17` (lines 1053–1073).
- **Why It Matters:** `DM-AC-001`–`DM-AC-016` are high-level assertions rather than testable verification scenarios (e.g., `DM-AC-004` does not state verifying `PERMISSION DENIED` on cross-schema writes; `DM-AC-006` does not specify testing a simulated crash between commit and notification).
- **Proposed Correction:** Add concrete verification methods/scenarios for each `DM-AC-*` entry (or map them explicitly to integration tests in `SPEC-017`).

---

## 3. Missing Entities & Relationships Summary

| Missing Item | Source Requirement | Target Schema |
|---|---|---|
| `AuditEvent` | `SPEC-002 §17.1`, `FR-176`, `SR-010`, `UC-018` | `sentinel_app` / `sentinel_ai` |
| `InvestigationEvent` | `SPEC-002 FR-180–FR-186`, `ERR-014`, `UC-008` | `sentinel_ai` |
| `InvestigationIteration` & `ModelUsage` | `SPEC-002 FR-112`, `FR-146`, `AIQ-010` | `sentinel_ai` |
| `EvaluationScenario` & `EvaluationResult` | `SPEC-002 AIQ-008–009`, `AC-012`, `UC-017` | `sentinel_ai` |
| `InvestigationDispatch` (definition in `§4` & `§5.1`) | `SPEC-004 §3.1`, `§7.1`, `§8.3` | `sentinel_app` |

---

## 4. Ownership & Consistency Risks

1. **Secret Delivery Risk (`H-04`):** Without a defined runtime secret-resolution boundary, implementers may be tempted to either copy plaintext API tokens into `InvestigationDispatch` or grant `sentinel_ai_runtime` read access to `sentinel_app.provider_configurations`—both violating `§7.2` and `§13`.
2. **Audit Split Risk (`H-01`):** With Go owning `Incident`/`Service` and Python owning `Investigation`/`Review`, omitting `AuditEvent` from `SPEC-004` risks inconsistent audit trails across the two services.
3. **Checkpoint vs. Domain State Drift (`§15`, `L-01`):** Restoring PostgreSQL backups or restarting after a crash without an explicit orphaned-`Running` reconciliation rule can leave investigations stuck in `Running` indefinitely.

---

## 5. Traceability Gaps

| `SPEC-002` / `SPEC-003` Item | Gap in `SPEC-004` |
|---|---|
| `FR-022` (Incident tags), `FR-037` (Service active flag) | Missing attributes in `§4.1`, `§4.2` |
| `FR-073` (`timestamp_available`), `FR-078` (`is_observed`), `§6.2` evidence types | Missing attributes / mismatched type list in `§4.7` |
| `FR-112` (Iteration history), `FR-146` (Model usage) | Missing entities/attributes in `§4.6`, `§4.12` |
| `FR-176`, `SR-010`, `§17.1` (Audit events) | Missing `AuditEvent` entity |
| `FR-180–FR-186`, `ERR-014` (Investigation events & replay) | Missing `InvestigationEvent` entity |
| `§9.2` (12-section RCA report) | Missing sections in `§4.10` (`contradicting_evidence`, `alternative_hypotheses`, `confidence_assessment`, `missing_information`, `review_status`) |
| `AIQ-008–009`, `AC-012`, `UC-017` (Synthetic evaluation) | Missing evaluation entities |

---

## 6. Cross-Specification Impacts

- **`SPEC-004` only:** All findings `H-01`–`H-05`, `M-01`–`M-06`, and `L-01`–`L-02` can be resolved directly in `SPEC-004` without altering `SPEC-001`, `SPEC-002` (`v1.1`), or `SPEC-003` (`v1.1`), since `SPEC-002` and `SPEC-003` already establish the canonical `SPEC-004`–`SPEC-020` index and domain requirements.

---

## 7. Final Recommendation

**Approve with Changes.**  
`SPEC-004` has a very strong architectural foundation (Go/Python schema isolation, outbox dispatch, bounded evidence, and LangGraph checkpoint separation). Adding the missing entities (`AuditEvent`, `InvestigationEvent`, `IterationRecord`/`ModelUsage`, `EvaluationResult`, and `InvestigationDispatch` in `§4`/`§5.1`), clarifying `ProviderConfiguration` secret resolution for Python, aligning `§19` to the canonical `SPEC-005`–`SPEC-020` index, and filling in the missing `SPEC-002` attributes will make it complete and ready for `SPEC-005` and downstream design specs.
