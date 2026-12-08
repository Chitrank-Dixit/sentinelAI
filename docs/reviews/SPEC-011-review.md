# SPEC-011 Security Architecture & Threat Model Review

| Field | Value |
|---|---|
| Document Reviewed | `specs/spec11.md` (SPEC-011 v1.0 — Target path: `docs/06-security/security-architecture-and-threat-model.md`) |
| Review Date | 2026-12-08 |
| Reviewer | SentinelAI Security & Architecture Review |
| Overall Status | **BLOCKED** |
| Final Approval Recommendation | **Do Not Approve** — Resolve Critical trust-boundary conflict (`SPEC-005 ADR-001` / `SPEC-010 v1.1` vs `SPEC-011 §3.2`/`§8.2`) and missing authentication API contracts (`SPEC-008`) before implementing security controls |

> **Repository Path & Prerequisite Note**:
> - `AGENTS.md` and `SPECIFICATION_STATUS.md` are **not present** in the repository.
> - `docs/06-security/security-architecture-and-threat-model.md` does **not exist** at that path; all specifications reside at `specs/spec1.md` through `specs/spec11.md`. This review evaluates `specs/spec11.md` against `specs/spec1.md`–`specs/spec10.md` (`SPEC-008 v1.1`, `SPEC-009 v1.1`, `SPEC-010 v1.1`).

---

## 1. Review Summary

`SPEC-011` establishes strong foundational security principles for SentinelAI: STRIDE threat modeling (`§4`), clear separation of local-only vs. network-accessible deployment modes (`§5.2`), strict read-only observability guarantees (`§1.2`, `§19`), AI prompt-injection isolation (`§12`), schema-level database role separation (`§11`), and audit-vs-operational log separation (`§15.5`).

However, `SPEC-011 v1.0` is **BLOCKED** for implementation due to **two Critical findings** and **six Major findings**:

1. **Outdated Observability Trust Boundary (`CRIT-001`)**: `SPEC-011 §3.2`, `§8.2`, and `§12.3` assume Go owns the LGTM evidence gateway and that Python never contacts Loki/Prometheus/Tempo, contradicting `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, and `SPEC-010 v1.1 §3.1` (where Python `src/providers/` owns read-only LGTM adapters).
2. **Missing Authentication/Session API Contracts (`CRIT-002`)**: `§5.3`–`§5.4` and `SEC-AC-003`/`SEC-AC-026` require login, logout, session expiration, and CSRF protection for network-accessible deployments, but `SPEC-008 v1.1` defines no auth/session endpoints and `SEC-OD-001`/`SEC-OD-003` remain unresolved.
3. **Major Gaps (`MAJ-001`–`MAJ-006`)**: Missing threat register entries (CSRF, SSE auth, idempotency/concurrency, DNS-rebinding SSRF, incident/review prompt injection), unnamed crypto/hashing algorithms (`SEC-OD-005`), container loopback port-binding ambiguity (`SEC-AC-004`), `X-Internal-Token` fail-closed mode alignment (`SEC-OD-004`), DNS-resolution SSRF checks, and unquantified request/rate limits (`SEC-AC-028`).

---

## 2. Overall Status

**Status: `BLOCKED`**

Security implementation must not proceed against `SPEC-011 v1.0` until `CRIT-001` (Python `src/providers/` trust boundary alignment) and `CRIT-002` (auth/session API contract & `SEC-OD-001` resolution) are explicitly addressed.

---

## 3. Critical Findings

### CRIT-001: Trust-Boundary Conflict with `SPEC-005 ADR-001`, `SPEC-008 v1.1`, and `SPEC-010 v1.1`
- **Severity**: Critical
- **Affected section**: `§3.2` (High-Level Security Architecture diagram), `§3.3`, `§8.2`, `§12.3`
- **Explanation**: `§3.2` depicts Go (`Domain and Integration Layer`) as the sole service connecting to Loki, Prometheus, and Tempo; `§8.2` states Python must call Go for *"Log evidence queries, Metrics evidence queries, Trace evidence queries, Deployment evidence queries"*; and `§12.3` states *"The model must not be able to: ... Bypass the Go evidence gateway."* However, `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, and `SPEC-010 v1.1 §3.1` assign read-only LGTM adapter execution, SSRF checks, and normalization to **Python (`src/providers/`)**.
- **Security impact**: Python's actual outbound LGTM network boundary, SSRF surface, and provider credential isolation from LLM prompts/logs/provenance are omitted from `SPEC-011`'s trust boundary model.
- **Recommended correction**: Update `§3.2`, `§3.3`, `§8.2`, and `§12.3` to align with `SPEC-005 ADR-001` and `SPEC-010 v1.1` (Python `src/providers/` performs read-only LGTM queries with SSRF/redirect/redaction controls, while credentials are strictly isolated from LLM prompts, logs, provenance, and the browser).

### CRIT-002: Missing Public Authentication & Session API Contracts in `SPEC-008`
- **Severity**: Critical
- **Affected section**: `§5.3`, `§5.4`, `§7.6`, `§20` (`SEC-AC-003`, `SEC-AC-026`), `§21` (`SEC-OD-001`, `SEC-OD-003`), `§22.4`
- **Explanation**: `§5.2`–`§5.4` mandate authentication, local account setup, session cookies (`HttpOnly`, `Secure`, `SameSite`), logout invalidation, and CSRF protection in network-accessible mode. Yet `SPEC-008 v1.1` has no `/api/v1/auth/*` endpoints, and `SEC-OD-001` (MVP auth mechanism) and `SEC-OD-003` (session lifetime) remain open.
- **Security impact**: Network-accessible mode (`SEC-AC-003`) cannot be implemented or verified without concrete auth endpoints and session lifecycle rules.
- **Recommended correction**: Resolve `SEC-OD-001` and `SEC-OD-003` (e.g., local admin account + signed `HttpOnly` session cookies or bearer tokens, with explicit idle/absolute lifetimes) and propose the required `/api/v1/auth/*` endpoints as an explicit `SPEC-008` update per `§22.4`.

---

## 4. Major Findings

### MAJ-001: Threat Register Gaps (`§4.4`)
- **Severity**: Major
- **Affected section**: `§4.3`, `§4.4`
- **Explanation**: The STRIDE Threat Register (`SEC-TH-001`–`SEC-TH-020`) omits five concrete threats present in the architecture:
  1. **CSRF** against cookie-authenticated state-changing endpoints (`§7.6`).
  2. **SSE Stream Authorization & Reconnect Hijacking** (`GET /api/v1/investigations/{id}/events`).
  3. **Idempotency-Key / Optimistic Concurrency Tampering** (`SPEC-008 v1.1 §13`).
  4. **DNS-Rebinding / Redirect-Based SSRF** (`§10.2`, `§10.5`).
  5. **Prompt Injection via User Incident Descriptions & Review Comments** (`§12.1` mentions incident descriptions, `SEC-TH-007` only covers logs).
- **Security impact**: Unmapped threats violate `§23` (*"Every security requirement must map to: Threat ID"*).
- **Recommended correction**: Add `SEC-TH-021`–`SEC-TH-025` to `§4.4` covering these five threats.

### MAJ-002: Unspecified Password Hashing & At-Rest Encryption Algorithms (`§5.3`, `§9.3`)
- **Severity**: Major
- **Affected section**: `§5.3`, `§9.3`, `§20` (`SEC-AC-005`, `SEC-AC-012`), `§21` (`SEC-OD-005`)
- **Explanation**: `§5.3` refers generically to *"a modern password-hashing algorithm"*, and `§9.3` requires encrypting persisted PostgreSQL credentials at rest without naming an algorithm or key-versioning scheme (`SEC-OD-005` left open).
- **Security impact**: `SEC-AC-005` and `SEC-AC-012` cannot be objectively verified without concrete cryptographic standards.
- **Recommended correction**: Specify `Argon2id` (or `bcrypt`) for password hashing in `§5.3` and `AES-256-GCM` (or `Fernet`) with versioned `key_id` metadata for persisted secrets in `§9.3`.

### MAJ-003: Container Loopback Binding Ambiguity (`§5.2`, `SEC-AC-004`)
- **Severity**: Major
- **Affected section**: `§5.2`, `§20` (`SEC-AC-004`)
- **Explanation**: `§5.2` requires *"Bind public application access to loopback by default"* (`SEC-AC-004`). In Podman Compose, binding a container's internal HTTP server socket to `127.0.0.1` breaks host port forwarding (`-p 127.0.0.1:8000:8000`) and inter-container communication (`frontend -> http://app:8000`).
- **Security impact**: Literal in-container loopback binding breaks the containerized Compose stack.
- **Recommended correction**: Clarify in `§5.2` and `SEC-AC-004` that container processes bind to container-network interfaces while **host port publishing** in `compose.yaml` binds exclusively to `127.0.0.1` by default.

### MAJ-004: Internal Service Token (`X-Internal-Token`) Fail-Closed Mode Alignment (`§8.3`)
- **Severity**: Major
- **Affected section**: `§8.1`, `§8.3`, `§9.4`, `§20` (`SEC-AC-008`), `§21` (`SEC-OD-004`)
- **Explanation**: `SPEC-005 ADR-002` and `SPEC-008 v1.1 §4.6` standardize internal auth on `X-Internal-Token`. `SPEC-011 §8.3` leaves `SEC-OD-004` open without referencing `X-Internal-Token` and does not address fail-closed enforcement: currently `src/api/routes.py:verify_internal_token` bypasses token verification when `SENTINEL_INTERNAL_TOKEN` is unset, violating `§1.2` (*"Fail closed for authorization and security validation"*) in network-accessible deployments.
- **Security impact**: If deployed beyond loopback without setting `SENTINEL_INTERNAL_TOKEN`, `/internal/v1/*` endpoints would remain unauthenticated.
- **Recommended correction**: Standardize `X-Internal-Token` in `§8.3`, mandate non-empty `SENTINEL_INTERNAL_TOKEN` (fail-closed startup or `401`) whenever `network-accessible` mode is enabled, and document rolling-restart token rotation.

### MAJ-005: DNS-Resolution SSRF & Redirect Revalidation Gap (`§10.2`, `§10.3`)
- **Severity**: Major
- **Affected section**: `§10.2`, `§10.3`, `§20` (`SEC-AC-014`, `SEC-AC-015`)
- **Explanation**: `§10.2` requires DNS and resolved-address checks at connection time, while `SPEC-010 v1.1` / `src/url_guard.py` currently only validate static URL strings/IP literals and disable redirects (`follow_redirects=False`).
- **Security impact**: A DNS record resolving to `169.254.169.254` would bypass static URL validation.
- **Recommended correction**: Specify whether MVP implements pre-connect DNS IP resolution validation (`socket.getaddrinfo` checked against blocked metadata/link-local ranges) or documents DNS-rebinding mitigation via `SPEC-013` container egress rules.

### MAJ-006: Unquantified Request, Rate-Limit, and CORS Header Controls (`§7.3`–`§7.5`, `§20 SEC-AC-028`)
- **Severity**: Major
- **Affected section**: `§7.3`, `§7.4`, `§7.5`, `§20` (`SEC-AC-027`, `SEC-AC-028`)
- **Explanation**: `§7.3`–`§7.4` and `SEC-AC-028` lack concrete numeric bounds (whereas `SPEC-008 v1.1 §14.4` already defines `1 MiB` body, `4 KiB` query, `10` concurrent SSE connections). Additionally, `§7.5` requires restricting permitted CORS methods and headers (`allow_methods`, `allow_headers`), whereas `src/main.py` currently uses `allow_methods=["*"]` and `allow_headers=["*"]` with `allow_credentials=True`.
- **Security impact**: `SEC-AC-028` is untestable without bounds, and wildcard CORS methods/headers weaken `§7.5`.
- **Recommended correction**: Reference `SPEC-008 v1.1 §14.4` limits in `§7.3`/`SEC-AC-028`, define baseline rate-limit defaults, and tighten `allow_methods` / `allow_headers` allowlists in `§7.5`.

---

## 5. Minor Findings

- **MIN-001 (`§13.4`, `§22.3` Redaction Provenance)**: States *"Ensure the normalized evidence contract can represent redaction status. Any required schema changes must be proposed through SPEC-007"*. `SPEC-007 v1.1` already defines `EvidenceItem.redacted: bool`; update `§13.4` and `§22.3` to reference it as implemented.
- **MIN-002 (`§16.3` Non-Root Containers)**: Requires running containers as non-root where practical; current `Containerfile` and `frontend/Containerfile` do not yet specify a non-root `USER`. Coordinate explicit `USER` enforcement in `SPEC-013`.
- **MIN-003 (`§18.4`, `§20 SEC-AC-031` Scanning Tools)**: Leaves dependency, container, and secret scanning tools unnamed (`SEC-OD-014`); recommend concrete MVP baseline tools (`uv`/`pip-audit`, `npm audit`, `trivy`, `gitleaks`).
- **MIN-004 (`§13.3` Redaction Rules)**: References configurable baseline rules (`SEC-OD-009`) without explicitly noting the existing `src/providers/redaction.py` secret patterns (`Bearer`, `api_key`, `password`, email/token scrubbing) as the MVP baseline.

---

## 6. Threat Model Gaps

1. Missing `SEC-TH` for **CSRF** on cookie-authenticated mutations (`§7.6`).
2. Missing `SEC-TH` for **SSE stream authorization / reconnect snooping** (`SPEC-008 v1.1 §11.9`).
3. Missing `SEC-TH` for **Idempotency-Key / optimistic concurrency tampering** (`SPEC-008 v1.1 §13`).
4. Missing `SEC-TH` for **DNS-rebinding / redirect SSRF** (`§10.2`, `§10.5`).
5. Missing `SEC-TH` for **prompt injection via user-supplied incident descriptions or review comments** (`§12.1`).

---

## 7. Cross-Specification Conflicts

| Conflict Area | SPEC-011 | Authoritative Spec(s) | Resolution Needed |
|---|---|---|---|
| **LGTM Gateway Ownership (`§3.2`, `§8.2`, `§12.3`)** | Go owns LGTM gateway; Python calls Go for evidence | `SPEC-005 ADR-001`, `SPEC-008 v1.1 §9.2`, `SPEC-010 v1.1 §3.1` (Python `src/providers/` owns LGTM adapters) | Update `SPEC-011 §3.2`, `§8.2`, `§12.3` to match `SPEC-005 ADR-001` & `SPEC-010 v1.1`. |
| **Auth/Session Endpoints (`§5.3`–`§5.4`)** | Requires login/logout/session/CSRF in network-accessible mode | `SPEC-008 v1.1` (no `/api/v1/auth/*` endpoints defined) | Resolve `SEC-OD-001` and add auth endpoints to `SPEC-008`. |
| **CORS Methods/Headers (`§7.5`)** | Restrict permitted methods and headers | `src/main.py` (`allow_methods=["*"]`, `allow_headers=["*"]`) | Define explicit allowlists in `SPEC-011 §7.5` and tighten `src/main.py`. |

---

## 8. Authentication and Authorization Review

- **Strengths**: Clearly separates authentication from authorization (`§6.1`), distinguishes local-only vs. network-accessible modes (`§5.2`), forbids default credentials (`§5.2`, `§5.3`), requires `HttpOnly`/`Secure`/`SameSite` cookies (`§5.4`), and prohibits trusting client-supplied IDs as proof of authorization (`§6.3`).
- **Gaps**: Missing `/api/v1/auth/*` endpoints (`CRIT-002`), container loopback port-binding clarification (`MAJ-003`), and fail-closed `X-Internal-Token` enforcement (`MAJ-004`).

---

## 9. Secret-Management Review

- **Strengths**: Comprehensive secret inventory (`§9.1`), forbids secrets in code/images/frontend/logs/errors (`§9.2`), requires separate key storage (`§9.3`), non-disclosing rotation (`§9.4`), and pre-persistence redaction (`§9.5`).
- **Gaps**: Unspecified encryption/hashing algorithms (`MAJ-002`: Argon2id/bcrypt + AES-256-GCM/Fernet with `key_id` versioning).

---

## 10. AI Security Review

- **Strengths**: Treats telemetry and model output as untrusted (`§12.1`, `§12.4`), enforces allowlisted schemas/tools (`§12.3`), prohibits shell/SQL/file/prod-mutation (`§12.3`), validates evidence IDs before reports (`§12.4`), forbids silent local-to-external LLM fallback (`§12.5`), and aligns execution budgets with `SPEC-006` (`§12.6`).
- **Gaps**: `§12.3` references bypassing the "Go evidence gateway" instead of Python's `src/providers/` boundary (`CRIT-001`), and `§4.4` omits prompt injection via incident descriptions/review comments (`MAJ-001`).

---

## 11. Network and Deployment Security Review

- **Strengths**: Explicitly balances self-hosted Podman Compose private endpoints against prohibited SSRF targets (`§10.3`), disables arbitrary redirects (`§10.5`), enforces PostgreSQL schema/role isolation (`§11.1`–`§11.2`), and covers container/supply-chain/backup security (`§16`–`§17`).
- **Gaps**: Container loopback clarification (`MAJ-003`), DNS-resolution SSRF enforcement (`MAJ-005`), non-root `USER` in `Containerfile`s (`MIN-002`), and concrete scanning tools (`MIN-003`).

---

## 12. Acceptance Criteria Review

`SEC-AC-001` through `SEC-AC-034` have unique IDs and strong trust-boundary coverage, but:
- `SEC-AC-004` needs clarification for container host-port loopback binding (`MAJ-003`).
- `SEC-AC-005`, `SEC-AC-012`, `SEC-AC-028` lack concrete algorithm/numeric thresholds (`MAJ-002`, `MAJ-006`).
- `SEC-AC-003` & `SEC-AC-026` depend on `SPEC-008` auth/session endpoints (`CRIT-002`).

---

## 13. Recommended Corrections

| Priority | Target Section(s) | Correction |
|---|---|---|
| **P0** | `§3.2`, `§3.3`, `§8.2`, `§12.3` | Align observability trust boundary with `SPEC-005 ADR-001`, `SPEC-008 v1.1`, and `SPEC-010 v1.1` (Python `src/providers/` LGTM adapters). |
| **P0** | `§5.3`, `§5.4`, `§21` (`SEC-OD-001`, `003`), `§22.4` | Finalize MVP auth/session mechanism and specify `/api/v1/auth/*` contracts for `SPEC-008`. |
| **P1** | `§4.4` | Add `SEC-TH-021`–`SEC-TH-025` (CSRF, SSE auth, idempotency/concurrency, DNS-rebinding SSRF, incident/review prompt injection). |
| **P1** | `§5.3`, `§9.3`, `§21` (`SEC-OD-005`) | Specify Argon2id/bcrypt and AES-256-GCM/Fernet with versioned `key_id`s. |
| **P1** | `§5.2`, `§20` (`SEC-AC-004`) | Clarify host-port `127.0.0.1` binding in `compose.yaml` vs container-internal socket binding. |
| **P1** | `§8.3`, `§21` (`SEC-OD-004`) | Reference `X-Internal-Token` and mandate fail-closed enforcement in network-accessible mode. |
| **P1** | `§10.2`, `§10.3` | Specify pre-connect DNS IP resolution validation against blocked metadata/link-local ranges. |
| **P1** | `§7.3`–`§7.5`, `§20` (`SEC-AC-028`) | Reference `SPEC-008 v1.1 §14.4` numeric limits and tighten CORS `allow_methods`/`allow_headers`. |
| **P2** | `§13.4`, `§16.3`, `§18.4`, `§22.3` | Reference `EvidenceItem.redacted`, note `USER` non-root alignment with `SPEC-013`, and name baseline scanning tools. |

---

## 14. Final Approval Recommendation

**Recommendation: `Do Not Approve` (Overall Status: `BLOCKED`)**

`SPEC-011` must be updated to reconcile the `SPEC-005 ADR-001` / `SPEC-010 v1.1` observability trust boundary (`CRIT-001`) and resolve the `SPEC-008` authentication/session contract gap (`CRIT-002`) before security implementation begins.
