# Specification Review: SPEC-005 (System Architecture and Service Boundaries)

| Metadata | Value |
|---|---|
| **Reviewed Document** | `SPEC-005: System Architecture and Service Boundaries` (v1.0, `specs/spec5.md`; target path `docs/01-architecture/system-architecture.md`) |
| **Reference Documents** | `SPEC-001` (`specs/spec1.md` v1.1), `SPEC-002` (`specs/spec2.md` v1.1), `SPEC-003` (`specs/spec3.md` v1.1), `SPEC-004` (`specs/spec4.md` v1.1) |
| **Review Date** | 2026-12-07 |
| **Recommendation** | **Rework** (targeted architectural reconciliation required before downstream `SPEC-006+` and Go/Next.js implementation) |

> [!NOTE]
> Repository path note: `AGENTS.md` was not present in the workspace root, and specifications are located in `specs/spec1.md`–`spec5.md` rather than `docs/00-overview/` and `docs/01-architecture/`. No source specifications, application code, container files, or SQL migrations were modified or generated during this review.

---

## 1. Overall Assessment

`SPEC-005` clearly articulates SentinelAI's modular-monolith philosophy (`§3.8`, `§17.3`), three-tier container topology (`sentinel-web`, `sentinel-api`, `sentinel-ai`), Podman Compose deployment profiles (`Core`, `Web`, `Observability`, `Full`), read-only production access (`§3.7`, `§10.5`), and local model host-connectivity awareness (`§16.5`).

However, the specification contains **major architectural contradictions and missing communication contracts** that directly affect implementation:
1. **Observability Gateway Ownership vs. Evidence Ownership (`C-01`)**: `SPEC-005` forbids Python from accessing Grafana LGTM directly (`§6.3`, `§7.4`, `§10.1`) and assigns evidence normalization to Go (`§10.3`), creating dual evidence-schema ownership, a circular `Go ↔ Python` HTTP dependency, and a direct contradiction with the existing Python implementation (`src/providers/`).
2. **Missing Read/Review/Model-Test Communication Paths (`H-04`, `H-05`)**: `§8.2` omits how Go reads Python-owned `Evidence`, `Hypotheses`, `RCA Reports`, and `Reviews`, how `Review` submissions (`UC-012`) reach Python, and how Go proxies model connectivity tests (`UC-003`) to Python.
3. **Missing Container Diagram (`H-01`)** despite `ARCH-AC-001` requiring it, and **ambiguous SSE replay / event persistence (`H-02`)** across the `Python → Go → Browser` hop.
4. **Canonical Specification Numbering Drift (`H-03`)**: `§21` introduces yet another `SPEC-006`–`SPEC-015` numbering scheme that conflicts with `SPEC-002 §22`, `SPEC-003 v1.1 §10`, and `SPEC-004 v1.1 §19`.

---

## 2. Findings Grouped by Severity

### Critical Findings

#### C-01: Observability Gateway Ownership Contradiction & Dual Evidence-Normalization Coupling (`§6.3`, `§7.2`, `§7.4`, `§10.1`, `§10.3`)
- **Affected Sections:** `SPEC-005 §6.2` (line 238), `§6.3` (lines 282–283), `§7.2` (line 340), `§7.4` item 4 (line 366), `§8.2` (line 387), `§10.1`–`§10.4` (lines 491–527), `ARCH-AC-006`.
- **Explanation:**
  - `SPEC-005` prohibits Python from connecting directly to Grafana LGTM (`§6.3`, `§7.4`) and assigns all observability adapters and **response normalization** to Go (`§10.3`: *"Normalize provider responses"*).
  - At the same time, `SPEC-004 §3.2` and `SPEC-005 §7.2` assign authoritative ownership of `Evidence` to Python, and `SPEC-004 v1.1 §4.5` explicitly describes Python resolving `secret_reference` for provider credentials at runtime.
  - Furthermore, the current Python AI Engine (`src/providers/loki.py`, `prometheus.py`, `tempo.py`) already implements LGTM adapters directly in Python.
  - Having Go normalize provider responses into evidence DTOs and return them over HTTP to Python introduces: (a) **duplicated evidence schemas** (`backend/internal/evidence/` and `ai-engine/app/schemas/`), (b) **circular `Go ↔ Python` HTTP coupling** (`Go → Python` for dispatch, `Python → Go` for telemetry), and (c) **contradiction with `SPEC-004 v1.1 §4.5`** and the current codebase.
- **Proposed Correction:**
  - Resolve this explicitly via an ADR (`ADR-001`):
    - **Option A (Keep Go Gateway per `SPEC-005 §10`):** Clarify that Go's gateway returns *normalized transport DTOs* (not persisted `Evidence` records) while Python owns canonical `Evidence` persistence, update `SPEC-004 §4.5` accordingly, and schedule migrating `src/providers/` out of Python into Go.
    - **Option B (Python-Owned Telemetry Adapters):** Keep LGTM retrieval inside Python (matching `src/providers/` and `SPEC-004 v1.1 §4.5`), eliminate the `Python → Go` telemetry hop, and update `SPEC-005 §6.3`, `§7.4`, `§10`, and `ARCH-AC-006`.

---

### High Findings

#### H-01: Missing Container Architecture Diagram (`§6`, `ARCH-AC-001`)
- **Affected Sections:** `SPEC-005 §6` (lines 172–319), `§19` (`ARCH-AC-001`, line 870).
- **Explanation:** `ARCH-AC-001` requires documented *context and container architecture diagrams*. `SPEC-005 §4.3` provides a System Context diagram, but `§6` contains no Container Architecture diagram illustrating `sentinel-web`, `sentinel-api`, `sentinel-ai`, `sentinel-postgres` (with `sentinel_app`, `sentinel_ai`, `sentinel_checkpoints` schemas), Grafana LGTM, and external Ollama/LM Studio with protocols and trust boundaries.
- **Proposed Correction:** Add a Mermaid container architecture diagram in `§6` (and a sequence diagram for Investigation Dispatch + SSE in `§9`/`§12`).

#### H-02: Missing Internal Read, Review, and Model-Test Communication Paths (`§6.2`, `§8.2`, `§9`, `§11`)
- **Affected Sections:** `SPEC-005 §6.2`, `§7.1`, `§7.2`, `§8.2` (lines 382–392), `§9`, `§11`.
- **Explanation:** Because `sentinel-web` only calls Go (`§6.1`) and Go cannot directly write/own Python tables (`§7.4`), `§8.2` omits critical `Go → Python` communication paths:
  1. Reading Python-owned `Investigation`, `Evidence`, `Hypothesis`, `RCAReport` (including Markdown export), and `AuditEvent` data for the frontend.
  2. Forwarding `Submit Review` (`UC-012`) from Go to Python.
  3. Forwarding `Test Model Provider Connectivity` (`UC-003`) and runtime model config updates from Go to Python (`§11`).
- **Proposed Correction:** Add `Go → Python` internal HTTP/JSON paths in `§8.2` for investigation queries, review submission, audit retrieval, and model connectivity checks, and clarify whether Go has read-only SQL access to `sentinel_ai` or proxies Python's internal REST API (`ADR-004`).

#### H-03: Event Persistence & SSE `Last-Event-ID` Replay Ambiguity Across `Python → Go → Browser` (`§8.2`, `§12.2`, `§12.4`)
- **Affected Sections:** `SPEC-005 §8.2` (line 387), `§12.1`–`§12.4` (lines 584–624).
- **Explanation:** `§12.2` requires Python to push events to Go and Go to publish SSE to the browser, while `§12.4` requires reconnection and ordering. `SPEC-005` does not specify:
  - What happens if Go restarts or is momentarily unreachable when Python pushes an event (`Python → Go` HTTP failure).
  - Where `InvestigationEvent` (`SPEC-004 v1.1 §4.14`) is persisted and how `Last-Event-ID` replay works when a browser reconnects to Go (does Go query Python's event history endpoint or buffer events locally?).
- **Proposed Correction:** Define the durable event flow in `§12.2`/`§12.4`: Python persists `InvestigationEvent` with monotonic `sequence_id` in `sentinel_ai.investigation_events` (`SPEC-004 v1.1 §4.14`) before pushing to Go; on browser reconnect with `Last-Event-ID`, Go fetches missed events from Python's internal replay endpoint before resuming live SSE streaming.

#### H-04: Cross-Specification Numbering Contradiction (`§12.4`, `§15`, `§21`)
- **Affected Sections:** `SPEC-005 §12.4` (line 623), `§15` (line 731), `§21` (lines 907–920).
- **Explanation:** `SPEC-005 §21` defines `SPEC-006`–`SPEC-015` with titles that contradict the canonical `SPEC-002 §22` / `SPEC-003 v1.1 §10` / `SPEC-004 v1.1 §19` index (e.g., `SPEC-005 §21` places Security at `SPEC-011` and UI/UX at `SPEC-009`, whereas the canonical index places LangGraph Workflow at `SPEC-011`, Frontend UX at `SPEC-014`, and Security at `SPEC-016`).
- **Proposed Correction:** Align `SPEC-005 §12.4`, `§15`, and `§21` with the canonical `SPEC-006`–`SPEC-020` index in `SPEC-002 §22`.

---

### Medium Findings

#### M-01: Missing Synthetic Demo Platform Deployment Profile & Trigger Flow (`§4.3`, `§16.4`)
- **Affected Sections:** `SPEC-005 §4.3` (line 145), `§6.3` (line 311), `§16.4` (lines 754–786).
- **Explanation:** `§4.3` depicts `Synthetic Demo Platform --> SentinelAI` and `§6.3` includes `evaluation/`, but `§16.4` defines no `demo`/`evaluation` Compose profile, and `§8.2` omits how `Administrator` triggers `UC-017` (`Run Synthetic Incident Evaluation`) via `Web → Go → Python`.
- **Proposed Correction:** Add an optional `demo` / `evaluation` profile note in `§16.4` and document the `Go → Python` evaluation trigger path in `§8.2`.

#### M-02: Undefined Internal API Authentication & Secret Delivery (`§8.3`, `§15`)
- **Affected Sections:** `SPEC-005 §8.3` (lines 393–402), `§15` (lines 718–731).
- **Explanation:** `§8.3` states *"A dedicated internal authentication mechanism must be defined"* without specifying an MVP baseline (e.g., shared internal service token via header over the private Compose network) or how Go-configured provider credentials (`Provider Configuration`) are delivered/resolved by Python for AI model providers (`§11.3`).
- **Proposed Correction:** Specify the MVP internal auth baseline in `§8.3` (and defer full mTLS/RBAC to `SPEC-016` Security) and reference `SPEC-004 v1.1 §4.5` (`secret_reference` resolution) for model/observability credentials.

#### M-03: Incomplete Startup Reconciliation & Outbox Retry Semantics (`§9.3`, `§14.2`, `§14.3`)
- **Affected Sections:** `SPEC-005 §9.3` (lines 438–453), `§14.3` (lines 671–678).
- **Explanation:** `§14.3` requires Python to reconcile investigation state before resuming after a restart, but omits the rule from `SPEC-004 v1.1 §15` (transitioning orphaned `Running`/`Queued` investigations without valid checkpoints to `Failed` or `Paused`). It also omits how Go's outbox handles `409 Conflict` / idempotent `200`/`202` responses when retrying dispatch after a Python restart.
- **Proposed Correction:** Explicitly reference the orphaned-checkpoint reconciliation rule in `§14.3` and define idempotent ack semantics for Go's dispatcher in `§9.3`.

#### M-04: Missing Concrete Podman Host-Connectivity & Profile Resource Estimates (`§16.5`, `§16.6`)
- **Affected Sections:** `SPEC-005 §16.5` (lines 787–796), `§16.6` (lines 797–808).
- **Explanation:** `§16.5` correctly warns against `localhost` inside containers, and `§16.6` requires documenting CPU/memory/storage requirements per profile (`Core`, `Web`, `Observability`, `Full`), yet neither concrete host alias guidance (`host.containers.internal`) nor resource estimates are provided.
- **Proposed Correction:** Specify `host.containers.internal` as the standard Podman host-gateway mechanism in `§16.5` and add an illustrative resource-budget table per profile in `§16.6`.

#### M-05: Directory Layout Prescription Diverges from Current Python Repository (`§6.2`, `§6.3`)
- **Affected Sections:** `SPEC-005 §6.2` (lines 224–256), `§6.3` (lines 288–318).
- **Explanation:** `§6.3` prescribes `ai-engine/app/...` while the current Python engine uses `src/` (`src/api/`, `src/engine/`, `src/llm/`, `src/persistence/`, `src/providers/`, `src/schemas/`, `src/eval/`). Even though marked "recommended", concrete conflicting paths create drift.
- **Proposed Correction:** Mark the layouts explicitly as illustrative examples or align `§6.3` with the repository's `src/` layout.

---

### Low Findings

#### L-01: Acceptance Criteria Measurability (`§19` `ARCH-AC-001`–`ARCH-AC-018`)
- **Affected Sections:** `SPEC-005 §19` (lines 866–888).
- **Explanation:** Criteria such as `ARCH-AC-008` (*"Investigation dispatch is durable and idempotent"*) and `ARCH-AC-013` (*"Failure and recovery boundaries are defined..."*) lack concrete verification conditions (e.g., simulated crash between outbox commit and HTTP dispatch, or verifying `Python` cannot write `sentinel_app`).
- **Proposed Correction:** Add a `Verification Method` column or Given/When/Then criteria for `ARCH-AC-001`–`ARCH-AC-018`.

---

## 3. Missing Diagrams & Interfaces

1. **Container Architecture Diagram (`§6`)**: Missing visual diagram of `sentinel-web`, `sentinel-api`, `sentinel-ai`, `sentinel-postgres`, LGTM, and Ollama/LM Studio (`ARCH-AC-001`).
2. **Sequence Diagrams (`§9`, `§12`)**: Missing end-to-end sequence diagrams for (a) Transactional Outbox Dispatch + LangGraph + SSE Replay, and (b) Cooperative Cancellation & Checkpoint Resume.
3. **Internal Read/Review/Model-Test Interfaces (`§8.2`)**: Missing `Go → Python` contracts for querying `Evidence`/`Reports`/`Evaluations`, submitting `Reviews`, and testing `ModelProvider` connectivity.

---

## 4. Cross-Specification Consistency Issues

| Issue | `SPEC-005` Section | Conflicting Spec / Code |
|---|---|---|
| Observability adapter ownership | `§6.3`, `§7.4`, `§10.1` (Go-only) | `SPEC-004 v1.1 §4.5` (Python resolves provider `secret_reference`) & `src/providers/` (Python LGTM adapters) |
| Subsequent spec numbering | `§12.4`, `§15`, `§21` (`SPEC-006`–`SPEC-015`) | `SPEC-002 §22`, `SPEC-003 v1.1 §10`, `SPEC-004 v1.1 §19` (`SPEC-006`–`SPEC-020`) |
| `AuditEvent` & `EvaluationResult` | Omitted from `§7.1`–`§7.2` & `§8.2` | `SPEC-004 v1.1 §4.13`, `§4.16`, `§7.1` |

---

## 5. Architecture Decisions Requiring ADRs

| ADR Candidate | Decision Needed | Impact |
|---|---|---|
| **ADR-001: Observability Gateway Ownership** | Go-owned LGTM gateway (`SPEC-005 §10`) vs. Python-owned LGTM adapters (`src/providers/`, `SPEC-004 §4.5`), and where response normalization occurs. | Determines whether `src/providers/` stays in Python or moves to Go. |
| **ADR-002: Internal API Auth & Secret Resolution** | Shared internal bearer/HMAC token vs. mTLS for `Go ↔ Python`, plus runtime `secret_reference` resolution. | Security boundary (`§8.3`, `§15`). |
| **ADR-003: Investigation Event Storage & SSE Replay** | Python persists `InvestigationEvent` (`sequence_id`) + Go queries replay endpoint on `Last-Event-ID` vs. Postgres `LISTEN/NOTIFY`. | `§12.2`, `§12.4`, `ERR-014`. |
| **ADR-004: Cross-Service Read Pattern** | Go proxies Python internal REST endpoints for `Evidence`/`Report`/`Audit` vs. read-only DB role on `sentinel_ai`. | `§7.4`, `§8.2`. |
| **ADR-005: Podman Local Model Connectivity** | `host.containers.internal` / `extra_hosts` convention for Ollama & LM Studio across Windows/macOS/Linux. | `§16.5`. |

---

## 6. Final Recommendation

**Rework.**  
While `SPEC-005` has strong architectural principles (modular monolith, Podman profiles, read-only observability, no premature Kafka/Redis/K8s), it has **unresolved contradictions**—most critically **C-01** (Go vs. Python observability adapter & evidence normalization ownership), **H-02** (missing `Go → Python` read, review, and model-test interfaces), **H-03** (SSE replay across the `Python → Go → Browser` hop), **H-01** (missing container diagram), and **H-04** (`SPEC-006+` numbering mismatch). Resolving these in `SPEC-005` (with `ADR-001`–`ADR-005`) before writing `SPEC-006+` or starting the Go/Next.js services will prevent costly rework.
