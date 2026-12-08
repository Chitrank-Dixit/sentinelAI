# SPEC-010 Architecture & Integration Review: Observability Integration Architecture

| Field | Value |
|---|---|
| Document Reviewed | `specs/spec10.md` (SPEC-010 v1.0 — Target path: `docs/05-integrations/observability-integration-architecture.md`) |
| Review Date | 2026-12-08 |
| Reviewer | SentinelAI Architecture Review |
| Overall Status | **BLOCKED** |
| Final Approval Recommendation | **Do Not Approve** — Resolve Critical service-ownership conflict (`SPEC-005 ADR-001` / `SPEC-008 v1.1` vs `SPEC-010 §3.1`) and missing deployment event API contracts before implementation |

> **Repository Path & Prerequisite Note**:
> - `AGENTS.md` and `SPECIFICATION_STATUS.md` are **not present** in the repository.
> - `docs/05-integrations/observability-integration-architecture.md` does **not exist** at that path; all specifications reside at `specs/spec1.md` through `specs/spec10.md`. This review evaluates `specs/spec10.md` against `specs/spec1.md`–`specs/spec9.md` (`SPEC-008 v1.1`, `SPEC-009 v1.1`).

---

## 1. Review Summary

`SPEC-010` defines thorough conceptual principles for Grafana LGTM integration: read-only telemetry access (`§15.3`), treating Grafana as optional visualization rather than a mandatory query proxy (`§1.1`, `§4.5`), distinguishing the OpenTelemetry Collector from queryable storage (`§4.6`), preserving provenance and partial failures (`§8.3`, `§9.4`, `§11.4`), and treating telemetry as untrusted input (`§15.4`).

However, `SPEC-010` is **BLOCKED** by **two Critical blockers** and **six Major findings**:

1. **Direct Service-Ownership Contradiction (`CRIT-001`)**: `SPEC-010 §3.1`–`§3.3` mandates that **Go** owns all LGTM adapters and that **Python must never connect to Loki/Prometheus/Tempo**, querying Go via `/internal/v1/evidence/{logs,metrics,traces,deployments}/query`. This directly contradicts **`SPEC-005 v1.1 ADR-001`** and **`SPEC-008 v1.1 §3.2`/`§9.2`**, which place the read-only LGTM adapters in **Python (`src/providers/`)** and removed those Go internal evidence query routes.
2. **Missing Deployment Event API Contracts (`CRIT-002`)**: `§4.1` and `§10.2` require a Go-owned deployment event registry/ingestion source for MVP (`OBS-AC-023`), but neither `SPEC-008 v1.1` nor `SPEC-010` defines the ingestion/query API endpoints.
3. **Major Technical & Spec Gaps (`MAJ-001`–`MAJ-006`)**: Missing concrete numeric bounds for query limits/timeouts/concurrency, missing concrete SSRF/redirect/TLS rules for self-hosted Compose vs cloud metadata, missing Loki/Prometheus/Tempo API-level safeguards (auto-step clamping, trace truncation), missing redaction rules in `§9`, unaligned provider health fields vs `SPEC-008 v1.1`, and omission of `SPEC-009` from parent dependencies.

---

## 2. Overall Status

**Status: `BLOCKED`**

Implementation must not begin against `SPEC-010 v1.0` until the Go-vs-Python observability adapter ownership conflict (`CRIT-001`) is explicitly resolved by human decision and `CRIT-002` / `MAJ-001`–`MAJ-006` are addressed.

---

## 3. Critical Findings

### CRIT-001: Direct Ownership Conflict with `SPEC-005 ADR-001` and `SPEC-008 v1.1` (Go vs. Python LGTM Adapters)
- **Severity**: Critical
- **Affected section**: `§3.1`, `§3.2`, `§3.3`, `§5.2`, `§7.3`, `§9.1`, `§15.2`, `§18` (`OBS-AC-001`, `OBS-AC-002`, `OBS-AC-025`), `§20.2`, `§20.5`
- **Explanation**: `SPEC-010` mandates that Go owns all Loki, Prometheus, Tempo, Grafana, and Deployment adapters (`backend/internal/observability/...`), that Python must not connect directly to Loki/Prometheus/Tempo, and that Python retrieves evidence solely through Go internal evidence APIs (`SPEC-008`). In contrast:
  - `SPEC-005 v1.1 ADR-001` assigns read-only LGTM adapter ownership to **Python (`src/providers/`)**.
  - `SPEC-008 v1.1 §3.2`, `§3.3`, `§9.2`, and `§9.5` were explicitly revised to reflect `SPEC-005 ADR-001`, removing `/internal/v1/evidence/{logs,metrics,traces,deployments}/query` and routing `/api/v1/integrations/observability/{provider}/test` to Python.
  - The active codebase already implements `src/providers/{loki,prometheus,tempo}.py` in Python.
- **Impact**: `SPEC-010` prescribes an architecture (`Go` adapters + `SPEC-008` internal evidence endpoints) that does not exist in `SPEC-008 v1.1` and contradicts `SPEC-005 ADR-001`.
- **Recommended correction**: Escalate for explicit human architectural decision:
  - **Option A (Align with `SPEC-005 ADR-001` & `SPEC-008 v1.1`)**: Update `SPEC-010` so Python (`src/providers/`) owns the read-only LGTM adapters and normalization while Go owns `provider_configurations`, `services`, and `deployments` metadata.
  - **Option B (Reverse `SPEC-005 ADR-001`)**: Formally supersede `SPEC-005 ADR-001` and update `SPEC-008 v1.1` to restore Go-owned `/internal/v1/evidence/*/query` endpoints.

### CRIT-002: Missing Deployment Event Ingestion and Query API Contracts
- **Severity**: Critical
- **Affected section**: `§3.1`, `§4.1`, `§10.1`–`§10.4`, `§17 (Phase 4)`, `§18` (`OBS-AC-023`), `§19` (`OBS-OD-009`)
- **Explanation**: `§4.1` and `§10.2` require an MVP deployment event registry/source owned by Go (`OBS-AC-023`), recording `service_id`, `deployment_id`, `deployed_at`, `version`, `environment`, `source`, and `metadata` (`SPEC-004 §4.4`). However, `SPEC-008 v1.1` defines no public or internal endpoints to ingest (`POST /api/v1/deployments`) or query (`GET /api/v1/deployments` / `GET /internal/v1/deployments`) deployment events, and `src/providers/` has no deployment adapter.
- **Impact**: Deployment correlation (`UC-007`, `OBS-AC-023`) cannot be implemented or tested without documented API contracts.
- **Recommended correction**: Either define the exact deployment ingestion/query endpoints in `SPEC-008` (and corresponding `SPEC-004` / `SPEC-007` payloads) or explicitly defer deployment ingestion to a post-MVP milestone with updated `OBS-AC-023`.

---

## 4. Major Findings

### MAJ-001: Missing Concrete Numeric Bounds for Query Limits, Timeouts, and Concurrency
- **Severity**: Major
- **Affected section**: `§4.2`, `§4.3`, `§7.2`, `§8.2`, `§14.1`, `§18` (`OBS-AC-013`, `OBS-AC-014`, `OBS-AC-015`), `§19` (`OBS-OD-005`, `OBS-OD-006`)
- **Explanation**: `§14.1` lists 8 required resource limits without providing concrete default values or upper bounds, deferring them to `OBS-OD-005` / `OBS-OD-006`. Meanwhile, `SPEC-006 v1.1 §13.3` already defines concrete defaults (`max_task_duration`: `10–60s`, `max_evidence_items`: `100`, `max_evidence_excerpt`: `2000` chars, `max_concurrent_tasks`: `4`, `max_results_per_query`: `50`).
- **Impact**: `OBS-AC-013`, `OBS-AC-014`, and `OBS-AC-015` cannot be verified objectively without concrete numeric thresholds.
- **Recommended correction**: Specify concrete MVP defaults and ceilings in `§14.1` aligned with `SPEC-006 §13.3` (e.g., max time window `24h`, max records per query `50`–`100`, max response body `5 MiB`, min PromQL step `15s`, per-query timeout `10s`, max concurrent provider requests `4`).

### MAJ-002: Missing Concrete SSRF, Redirect, and TLS Rules for Self-Hosted Compose Environments
- **Severity**: Major
- **Affected section**: `§15.1`, `§18`, `§20.6`
- **Explanation**: `§15.1` requires SSRF prevention, URL scheme restrictions, TLS validation, and avoiding arbitrary redirects, but defers all specifics to `SPEC-011` and provides no `OBS-AC` in `§18`. Crucially, it does not distinguish local Podman Compose service hosts (`http://loki:3100`, `http://prometheus:9090`, `http://tempo:3200`, `host.containers.internal`) from dangerous targets (`169.254.169.254` cloud metadata, `file://`/`gopher://` schemes, or open HTTP `301`/`302` redirects).
- **Impact**: Blanket RFC1918 blocking would break local LGTM containers, while omitting metadata IP blocking and `follow_redirects=false` leaves an SSRF risk.
- **Recommended correction**: Specify concrete MVP network rules in `§15.1` (`http://`/`https://` schemes only, `follow_redirects=false`, block link-local metadata `169.254.169.254` / `fd00:ec2::254`, permit explicit self-hosted Compose/private hosts) and add an `OBS-AC` for SSRF/scheme/redirect rejection.

### MAJ-003: Provider-Specific Technical Gaps (Loki, Prometheus, Tempo)
- **Severity**: Major
- **Affected section**: `§4.2`, `§4.3`, `§4.4`, `§19` (`OBS-OD-002`, `OBS-OD-003`, `OBS-OD-004`)
- **Explanation**:
  - **Loki (`§4.2`)**: Does not specify `/loki/api/v1/query_range` vs `/loki/api/v1/query`, nanosecond timestamp handling, or `direction=backward` + `limit` semantics.
  - **Prometheus (`§4.3`)**: Does not specify `/api/v1/query` & `/api/v1/query_range`, automatic `step` clamping for wide time ranges (to stay below Prometheus's 11,000-samples-per-series limit), or protection against high-cardinality regex matchers (`{__name__=~".+"}`).
  - **Tempo (`§4.4`)**: Tempo `/api/search` (TraceQL) vs `/api/traces/{traceID}` vary across Tempo versions, and single-trace responses can exceed several megabytes unless span/attribute truncation is enforced before normalization.
- **Impact**: Unclamped PromQL `step` or multi-MB Tempo trace responses can cause provider timeouts or OOMs.
- **Recommended correction**: Document the target HTTP API paths, automatic PromQL `step` clamping, label-matcher allowlists, and Tempo span/attribute truncation caps.

### MAJ-004: Missing Redaction Pipeline Requirement in Evidence Normalization (`§9`)
- **Severity**: Major
- **Affected section**: `§9.2`, `§9.4`, `§9.5`, `§15.4`
- **Explanation**: `§15.4` mentions *"Redact sensitive content where required"*, but `§9` (Evidence Normalization) omits redaction of secrets/tokens (API keys, Bearer tokens, passwords, private keys) before populating `EvidenceItem.snippet` (`<= 2000` chars) and `attributes`, and omits setting `redacted: true` (`SPEC-007 v1.1 §5.2`).
- **Impact**: Unredacted secrets in logs or span attributes could be persisted in PostgreSQL or sent to LLM providers.
- **Recommended correction**: Add deterministic secret/token redaction and `redacted = true` to `§9.2`, plus an `OBS-AC` verifying redaction on normalized `EvidenceItem`s.

### MAJ-005: Provider Configuration & Health Fields Exceed `SPEC-008 v1.1` Contracts
- **Severity**: Major
- **Affected section**: `§12.1`, `§12.3`, `§13.1`, `§19` (`OBS-OD-008`), `§20.5`
- **Explanation**: `§12.1` and `§13.1` specify fields such as `last_connectivity_check`, `last_successful_query`, `last_failure_category`, `configured_capabilities`, `environment_restrictions`, and `TLS settings`, whereas `SPEC-008 v1.1` (`ObservabilityProviderView` / `ProviderConnectivityResult`) exposes only `provider`, `enabled`, `base_url`, `auth_header`, `has_auth_token`, `max_results_per_query`, and `healthy`/`message`.
- **Impact**: `§13.1` diagnostics and `SPEC-009 §6.11` UI indicators cannot display `last_successful_query` or `last_failure_category` without extending `SPEC-008` schemas.
- **Recommended correction**: Either align `§12.1`/`§13.1` with `SPEC-008 v1.1` `ObservabilityProviderView` or propose the exact schema additions to `SPEC-008`.

### MAJ-006: `SPEC-009` Omitted from Parent Specifications and Dependencies
- **Severity**: Major
- **Affected section**: `Header`, `§1.1`, `§20`
- **Explanation**: `SPEC-009` (`UI/UX and Frontend Architecture`) directly depends on provider health/configuration views and partial-failure semantics (`SPEC-009 §6.1`, `§6.11`, `§9.1`), yet `SPEC-010` omits `SPEC-009` from `Parent Specifications` and `§20`.
- **Impact**: Breaks traceability between frontend provider-health UX and integration layer diagnostics.
- **Recommended correction**: Add `SPEC-009` to `Parent Specifications` and `§20`.

---

## 5. Minor Findings

- **MIN-001 (`§9.6` Duplicate Evidence)**: States deduplication must not remove distinct observations, but omits referencing `SPEC-007` deduplication key semantics (`(provider, raw_ref, timestamp, snippet_hash)`).
- **MIN-002 (`§11.2` Retry Policy)**: Requires bounded retries without stating concrete defaults (e.g., max 1–2 retries on `502`/`503`/`504`/`429` respecting `Retry-After` up to deadline; `0` retries on `400`/`401`/`403`/`404`).
- **MIN-003 (`§6.2` Multiple Telemetry Identifiers)**: Requires *"Multiple telemetry identifiers for one service"*, whereas `SPEC-004` / `TelemetryIdentifiers` has single-valued `otel_service_name` and `tempo_service_name` alongside label maps (`loki_labels`, `prometheus_labels`). Clarify whether label maps satisfy this or if `TelemetryIdentifiers` needs expansion.
- **MIN-004 (`§18` Load Test Thresholds)**: `OBS-AC-015` (bounded concurrency) and `OBS-AC-029` (bounded memory) lack concrete pass/fail thresholds (e.g., max concurrent requests `4`, max response buffer `5 MiB`).

---

## 6. Cross-Specification Conflicts

| Conflict Area | SPEC-010 | Authoritative Spec(s) | Resolution Needed |
|---|---|---|---|
| **LGTM Adapter Ownership (`§3.1`–`§3.3`)** | Go owns LGTM adapters; Python calls Go `/internal/v1/evidence/*/query` | `SPEC-005 v1.1 ADR-001` & `SPEC-008 v1.1 §9.2` (Python owns `src/providers/` LGTM adapters) | Explicit human ADR to keep Python adapters or move them to Go. |
| **Deployment Event APIs (`§10.2`)** | Requires Go deployment event registry/source for MVP | `SPEC-008 v1.1` (no `/deployments` public or internal endpoints) | Add `/deployments` endpoints to `SPEC-008` or defer in `SPEC-010`. |
| **Provider Diagnostics (`§13.1`)** | Exposes `last_successful_query`, `last_failure_category`, `capabilities` | `SPEC-008 v1.1` (`ObservabilityProviderView` omits those fields) | Align fields in `SPEC-008` or `SPEC-010`. |

---

## 7. Provider-Specific Technical Concerns

- **Loki (`§4.2`)**: Must target `/loki/api/v1/query_range`, handle nanosecond epochs, and bound both stream count and line limit to prevent oversized JSON payloads.
- **Prometheus (`§4.3`)**: Must clamp `step` dynamically (`max((end - start) / 250, min_step)`) so wide windows do not exceed Prometheus's 11,000-sample-per-series limit, and restrict arbitrary regex matchers.
- **Tempo (`§4.4`)**: Must cap `/api/search` results and truncate spans/attributes returned by `/api/traces/{traceID}` before normalization; must handle sampling gaps honestly.
- **Grafana (`§4.5`)**: Correctly treated as optional convenience/discovery, never a mandatory query proxy.
- **OpenTelemetry Collector (`§4.6`)**: Correctly distinguished as ingestion/export pipeline, not queryable historical storage.

---

## 8. Security Concerns

- **SSRF & Redirects (`§15.1`)**: Needs explicit `http:`/`https:` allowlist, `follow_redirects=false`, and link-local cloud metadata (`169.254.169.254`) blocking while still permitting local Podman Compose service names.
- **Credential Isolation (`§12.2`, `§15.2`)**: Note that if `SPEC-005 ADR-001` (Python-owned adapters) is retained, Python must resolve credentials at runtime within the internal Compose boundary without leaking them to LLMs, logs, provenance, or the browser — contradicting `SPEC-010 §15.2` (*"Do not expose credentials to Python"*).
- **Untrusted Telemetry & Redaction (`§15.4`)**: Must mandate secret/token redaction (`redacted=true`) during normalization (`§9.2`) and isolation delimiters before LLM prompts.

---

## 9. API and Data Contract Gaps

1. **`/internal/v1/evidence/{logs,metrics,traces,deployments}/query`**: Referenced by `SPEC-010 §3.1`, removed in `SPEC-008 v1.1 §9.2`.
2. **Deployment Event Endpoints (`§10.2`)**: Missing `POST/GET` contracts for recording and querying deployments.
3. **Provider Health & Capability Fields (`§13.1`)**: `last_successful_query`, `last_failure_category`, and `capabilities` are missing from `SPEC-008 v1.1` `ObservabilityProviderView`.

---

## 10. Acceptance Criteria Review

`OBS-AC-001` through `OBS-AC-030` have unique IDs and clear verification categories, but:
- `OBS-AC-001` & `OBS-AC-002` conflict with `SPEC-005 ADR-001` and `SPEC-008 v1.1`.
- `OBS-AC-013`, `OBS-AC-014`, `OBS-AC-015`, `OBS-AC-029` lack concrete numeric bounds/thresholds.
- Missing `OBS-AC`s for: SSRF/scheme/redirect validation (`§15.1`) and secret redaction on normalized `EvidenceItem` (`§9.2`, `§15.4`).

---

## 11. Recommended Corrections

| Priority | Target Section(s) | Correction |
|---|---|---|
| **P0** | `§3.1`–`§3.3`, `§5.2`, `§7.3`, `§9.1`, `§15.2`, `§18`, `§20.2` | Resolve Go vs. Python LGTM adapter ownership (`SPEC-005 ADR-001` & `SPEC-008 v1.1` vs `SPEC-010`) via explicit human decision. |
| **P0** | `§4.1`, `§10.2`, `§18` (`OBS-AC-023`) | Define deployment event ingestion/query API contracts in `SPEC-008` or explicitly defer deployment ingestion post-MVP. |
| **P1** | `§4.2`–`§4.4`, `§14.1`, `§18` | Add concrete numeric defaults/ceilings (`24h` window, `50–100` items, `5 MiB` body, `10s` timeout, `4` concurrent requests, PromQL `step` clamping, Tempo span truncation). |
| **P1** | `§15.1`, `§18` | Specify concrete SSRF rules (`http:`/`https:`, `follow_redirects=false`, block `169.254.169.254`, allow local Compose hosts) and add an `OBS-AC`. |
| **P1** | `§9.2`, `§15.4`, `§18` | Mandate secret/token redaction (`redacted = true`) in normalization and add an `OBS-AC`. |
| **P1** | `§12.1`, `§13.1`, `§19` (`OBS-OD-008`) | Align provider config/health fields with `SPEC-008 v1.1` or propose explicit `SPEC-008` schema updates. |
| **P2** | `Header`, `§6.2`, `§9.6`, `§11.2` | Add `SPEC-009` to parent specs, clarify `TelemetryIdentifiers` mapping, reference `SPEC-007` deduplication keys, and define retry bounds. |

---

## 12. Final Approval Recommendation

**Recommendation: `Do Not Approve` (Overall Status: `BLOCKED`)**

`SPEC-010` must be reconciled with `SPEC-005 ADR-001` and `SPEC-008 v1.1` regarding Go vs. Python observability adapter ownership (`CRIT-001`) and missing deployment event API contracts (`CRIT-002`) before any implementation is authorized.
