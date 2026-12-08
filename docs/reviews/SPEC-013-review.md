# SPEC-013 Review: Deployment, Operations and Lifecycle Management

## 1. Review Summary

- **Reviewed Document**: `specs/spec13.md` (v1.0 — Deployment, Operations and Lifecycle Management; target path `docs/08-operations/deployment-and-operations.md` does not exist in the workspace)
- **Reference Specifications & Runtime Files**: `specs/spec1.md` through `specs/spec12.md` (`v1.1` for `SPEC-005`–`SPEC-012`), `compose.yaml`, and `Containerfile`
- **Documentation Discovery Note**: `AGENTS.md`, `SPECIFICATION_STATUS.md`, `DECISIONS_PENDING.md`, and `docs/08-operations/deployment-and-operations.md` are not present in the repository; all specifications reside under `specs/spec1.md`–`specs/spec13.md`.
- **Scope**: Review-only operational and architectural audit. No Compose files, Containerfiles, deployment scripts, application code, or approved specifications were created or modified.

**Overall Assessment**: `SPEC-013` provides a solid, local-first Podman Compose operational model with clear separation of deployment profiles (`Core`, `Web`, `Observability`, `Full`, `External observability`), explicit `localhost`-in-container warnings for host-side LLM providers (`§9.3`), migration race prevention (`§13.3`), and realistic backup/restore validation requirements (`§14.5`). However, it contains one critical ownership conflict with `SPEC-005 v1.1 ADR-001` and six major operational gaps regarding SQLite-vs-PostgreSQL profile alignment, non-root container enforcement, `AES-256-GCM` key recovery testing, crash-restart investigation reconciliation, health endpoint paths, and repository layout/traceability.

---

## 2. Overall Status

**`PASS WITH CHANGES`**

---

## 3. Critical Findings

### `CRIT-001` — Stale Go-vs-Python Observability Provider Ownership and Network Topology

- **Finding ID**: `CRIT-001`
- **Severity**: Critical
- **Section & Requirement ID**: `§4.2`, `§4.3`, `§8.1`, `§15`, `§16.1`, `§16.4`
- **Explanation**: `§4.2` (Mermaid diagram `GO --> LG`), `§4.3` (*"Go owns public application APIs and observability provider access"* and *"Observability provider credentials remain under Go backend configuration"*), and `§15`/`§16` assign LGTM observability access and provider credentials to the Go backend. This directly conflicts with `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, `SPEC-010 v1.1 §3.1`, `SPEC-011 v1.1 §3.2`, and `SPEC-012 v1.1 §19`, where the **Python AI Engine (`src/providers/`)** owns LGTM adapters, provider credential decryption/use, and telemetry queries, while Go (when introduced) owns `provider_configurations` metadata, `services`, and `deployments`.
- **Why it matters**: Container network rules, secret mounts, and `depends_on` / health diagnostics built from `§4.2`/`§4.3` would route observability secrets to the wrong service and block the Python AI Engine from querying Loki, Prometheus, and Tempo.
- **Recommended Correction**: Update `§4.2`, `§4.3`, `§8.1`, and `§9.1` to reflect `SPEC-005 v1.1 ADR-001`: Python AI Engine connects to both LGTM/external observability providers and host/external model providers; Go (when present) connects to PostgreSQL and Python.
- **Other Specification Change Required**: No — `SPEC-005` through `SPEC-012` (`v1.1`) are already aligned.

---

## 4. Major Findings

### `MAJ-001` — Default Local SQLite Mode vs. PostgreSQL-Only Assumption and Port Exposure

- **Finding ID**: `MAJ-001`
- **Severity**: Major
- **Section & Requirement ID**: `§5.1`, `§6.4`, `§9.1`, `§10.1`, `§14.3`
- **Explanation**: `SPEC-013` assumes PostgreSQL is present in every profile (`§5.1`, `§6.4`, `§10.1`, `§14.3`), whereas the repository's `compose.yaml` defaults `app` to SQLite (`sqlite+aiosqlite:////app/data/sentinel.db` on volume `sentinel_data`) with `postgres` gated behind `profiles: ["postgres"]`. Additionally, `compose.yaml` currently publishes `postgres` port `5432:5432` on all interfaces rather than internal-only or `127.0.0.1:5432:5432`, which conflicts with `§9.1`.
- **Why it matters**: Operators following `§14.3` (*"PostgreSQL logical backups"*) on the default local profile would miss `sentinel_data` (`/app/data/sentinel.db`), and unguarded `5432:5432` host port binding violates `§9.1` and `SPEC-011 v1.1`.
- **Recommended Correction**: Document both the default local SQLite volume (`sentinel_data`) and the `postgres` profile (`postgres_data`) in `§5.1`, `§10.1`, and `§14.3`, and explicitly require `postgres` to remain internal-only (or `127.0.0.1`-bound when debugging) in `§9.1` and `compose.yaml`.
- **Other Specification Change Required**: No.

### `MAJ-002` — Non-Root Container and Least-Privilege Requirements Lack Concrete Enforcement

- **Finding ID**: `MAJ-002`
- **Severity**: Major
- **Section & Requirement ID**: `§6.1–§6.5`, `§22`, `OPS-AC-005`
- **Explanation**: `§6.2` and `§6.5` require running as a non-root user and `§22` mandates least privilege, but `SPEC-013` does not specify concrete non-root UID/GID standards, read-only code/rootfs expectations for non-dev profiles, or rootless Podman volume-ownership handling (`:Z` / `podman unshare`). The current `Containerfile` runs as `root` and `compose.yaml` mounts `.:/app:Z` read-write.
- **Why it matters**: Without concrete UID/GID and mount rules, `OPS-AC-005` cannot be objectively verified, and rootless Podman volume permissions frequently fail or silently run with elevated container privileges.
- **Recommended Correction**: Specify non-root `USER` requirements for production-like images in `§6.5`, distinguish dev bind-mount workflows from immutable/read-only non-dev mounts in `§22`, and document rootless Podman `:Z` SELinux labeling.
- **Other Specification Change Required**: No.

### `MAJ-003` — `AES-256-GCM` Key Backup and Restore Decryption Verification Gap

- **Finding ID**: `MAJ-003`
- **Severity**: Major
- **Section & Requirement ID**: `§8.4`, `§14.1`, `§14.5`, `OPS-AC-020`
- **Explanation**: `§8.4` states that *"Losing the key must not be silently interpreted as successful recovery"*, and `§14.5` lists restore checks (DB integrity, schema availability, investigation/RCA retrieval, checkpoint recovery), but neither section requires `§14.5` restore tests to verify decryption of stored `AES-256-GCM` provider credentials (`SqlIntegrationStore` / `SENTINEL_ENCRYPTION_KEYS`) or documents multi-key rotation retention across backups.
- **Why it matters**: A database restore without the matching encryption key leaves stored observability credentials unusable, which a basic investigation/RCA retrieval smoke test would fail to detect.
- **Recommended Correction**: Add encrypted-credential decryption verification to `§14.5` restore tests and document `SENTINEL_ENCRYPTION_KEYS` key-rotation retention requirements in `§8.4` and `§14.1`.
- **Other Specification Change Required**: No.

### `MAJ-004` — Missing Startup Reconciliation Rules for Crash-Interrupted `RUNNING` Investigations

- **Finding ID**: `MAJ-004`
- **Severity**: Major
- **Section & Requirement ID**: `§11.3`, `§11.4`, `§15`, `OPS-AC-015`
- **Explanation**: `§11.3` and `§15` require interrupted investigations to remain recoverable after container restarts and prohibit silently marking them `COMPLETED`. However, `SPEC-013` does not define startup reconciliation behavior for investigations left in `RUNNING` state after an ungraceful crash (`SIGKILL` / host power loss) — e.g., whether startup marks stale `RUNNING` rows as `PAUSED`/`FAILED` or automatically resumes from the last LangGraph checkpoint.
- **Why it matters**: Without deterministic startup reconciliation, crash-interrupted investigations remain stuck in `RUNNING` indefinitely in the database and UI.
- **Recommended Correction**: Specify startup reconciliation behavior for stale `RUNNING` investigations (reconciling to `PAUSED` or resuming from persisted LangGraph checkpoint per `SPEC-006`) and require restart-recovery testing in `§23`.
- **Other Specification Change Required**: No (aligns with `SPEC-006` checkpoint recovery).

### `MAJ-005` — Health Endpoint Paths and Status Codes Not Aligned with `SPEC-008`

- **Finding ID**: `MAJ-005`
- **Severity**: Major
- **Section & Requirement ID**: `§12.1–§12.3`, `OPS-AC-016`
- **Explanation**: `§12.3` requires independent liveness and readiness checks for Go and Python, without specifying concrete HTTP paths or status codes. Currently, the FastAPI app exposes `/api/v1/health` (which checks DB connectivity and returns `503` when DB is unavailable), acting as readiness rather than separate `/healthz` and `/readyz` probes.
- **Why it matters**: Container `healthcheck` directives and `§23` smoke tests require exact, agreed endpoint paths and `200`/`503` semantics.
- **Recommended Correction**: Document exact liveness and readiness paths and HTTP status expectations (`200` vs `503`) in `§12.3`, aligned with `SPEC-008`.
- **Other Specification Change Required**: No (or minor cross-reference to `SPEC-008` `/api/v1/health`).

### `MAJ-006` — Repository Structure Mismatch and Missing `Verification` Mapping in `OPS-AC`

- **Finding ID**: `MAJ-006`
- **Severity**: Major
- **Section & Requirement ID**: `§21`, `§24` (`OPS-AC-001`–`032`)
- **Explanation**: `§21` proposes `deploy/compose.yaml`, `deploy/scripts/*.sh`, and `docs/08-operations/`, whereas the actual repository places `compose.yaml` and `Containerfile` at the workspace root (with `frontend/Containerfile`) and runs on Windows PowerShell + Podman as well as Linux/WSL2. Additionally, `§24` (`OPS-AC-001`–`032`) lacks a `Verification` column mapping each acceptance criterion to smoke tests or `SPEC-012` checks.
- **Why it matters**: `deploy/scripts/*.sh` assumes POSIX bash only and conflicts with the actual root `compose.yaml` layout, while omitting `Verification` mappings weakens `§27` traceability.
- **Recommended Correction**: Align `§21` with the root `compose.yaml` / `Containerfile` layout, note cross-platform Podman CLI usage (PowerShell and POSIX shell), and add a `Verification` column to `§24`.
- **Other Specification Change Required**: No.

---

## 5. Minor Findings

### `MIN-001` — Document Podman Host-Gateway Configuration for Windows/WSL2

- **Finding ID**: `MIN-001`
- **Severity**: Minor
- **Section & Requirement ID**: `§9.3`
- **Explanation**: `§9.3` warns against using `localhost` inside containers and mentions Windows/WSL2/Podman testing, but does not reference `extra_hosts: ["host.containers.internal:host-gateway"]` (already configured in `compose.yaml`) or host-side Ollama bind settings (`OLLAMA_HOST`).
- **Why it matters**: Explicit `host.containers.internal` guidance prevents common local setup failures on Windows/WSL2 Podman.
- **Recommended Correction**: Document `host.containers.internal:host-gateway` and host-model bind/firewall troubleshooting in `§9.3` / Runbook #17.
- **Other Specification Change Required**: No.

### `MIN-002` — Clarify Alembic Single-Runner Migration Locking

- **Finding ID**: `MIN-002`
- **Severity**: Minor
- **Section & Requirement ID**: `§13.3`
- **Explanation**: `§13.3` prohibits multiple containers from racing on migrations, but does not specify how `app` startup migrations vs explicit one-shot `alembic upgrade head` commands are serialized when running with `compose`.
- **Why it matters**: Prevents concurrent `alembic` invocations during `podman compose up` or `run`.
- **Recommended Correction**: Record an explicit recommendation in `§13.3` / `OPS-OD-005` for an explicit pre-start migration command or advisory lock.
- **Other Specification Change Required**: No.

### `MIN-003` — Specify Atomic Snapshot Flag for Logical PostgreSQL Backups

- **Finding ID**: `MIN-003`
- **Severity**: Minor
- **Section & Requirement ID**: `§14.2`, `§14.3`, `OPS-AC-021`
- **Explanation**: `§14.2` requires application records and LangGraph checkpoints to be backed up consistently, and `§14.3` recommends logical backups, without specifying `pg_dump --single-transaction` (or quiescing SQLite writes / `.backup` API).
- **Why it matters**: Non-atomic backups across `sentinel_app`, `sentinel_ai`, and checkpoint tables can produce foreign-key or state mismatches on restore.
- **Recommended Correction**: Mandate transactional `pg_dump` (and SQLite online backup API / quiesced copy) in `§14.2`–`§14.3`.
- **Other Specification Change Required**: No.

### `MIN-004` — Cross-Reference Concrete `SPEC-008` / `SPEC-010` / `SPEC-012` Resource Defaults

- **Finding ID**: `MIN-004`
- **Severity**: Minor
- **Section & Requirement ID**: `§19.2`, `§19.3`
- **Explanation**: `§19.2` lists configurable concurrency and response limits without cross-referencing the concrete MVP bounds already established in `SPEC-008 v1.1 §14.4` (`10` concurrent SSE connections) and `SPEC-010 v1.1 §14.1` (`5 MiB` provider response cap, `4` concurrent provider requests).
- **Why it matters**: Ensures operational resource defaults remain consistent across specs.
- **Recommended Correction**: Cross-reference `SPEC-008 v1.1` and `SPEC-010 v1.1` defaults in `§19.2`.
- **Other Specification Change Required**: No.

---

## 6. Suggestions

### `SUG-001` — Standardize Container JSON Logging Configuration

- **Finding ID**: `SUG-001`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§17.1`, `OPS-OD-012`
- **Explanation**: Specify a consistent JSON log format and Podman log-driver rotation options (`max-size`, `max-file`) to prevent local disk exhaustion from container logs.
- **Why it matters**: Complements `§18` retention and `§19` disk monitoring.
- **Recommended Correction**: Add recommended container log-rotation defaults in `§17.1` / `OPS-OD-012`.
- **Other Specification Change Required**: No.

### `SUG-002` — Support Deterministic Mock Mode in Deployment Smoke Tests

- **Finding ID**: `SUG-002`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§23`, `OPS-AC-030`, `OPS-AC-031`
- **Explanation**: Allow `§23` smoke tests to run against `DeterministicMockModelClient` in CI Profile C when no host-side LLM is running.
- **Why it matters**: Enables automated Compose smoke testing in headless CI without requiring a multi-GB Ollama model.
- **Recommended Correction**: Document a `--mock-model` / `SENTINEL_LLM__PROVIDER=mock` smoke-test option in `§23`.
- **Other Specification Change Required**: No.

---

## 7. Cross-Specification Consistency Findings

| Spec | Area | Consistency Status | Notes |
|---|---|---|---|
| `SPEC-002` / `SPEC-004` | Persistence & PostgreSQL schemas | Consistent (with `MAJ-001`) | `§13.1` preserves schema ownership; `§5.1`/`§10.1` should also document default SQLite mode in `compose.yaml`. |
| `SPEC-005 v1.1` | Service ownership (`ADR-001`) | **Conflict (`CRIT-001`)** | `§4.2`, `§4.3`, `§8.1`, `§15` still assign observability provider access and credentials to Go instead of Python. |
| `SPEC-006` | LangGraph checkpoints & recovery | Gap (`MAJ-004`) | `§11.3` covers graceful shutdown; needs explicit startup reconciliation for crash-interrupted `RUNNING` investigations. |
| `SPEC-008 v1.1` | Health endpoints & SSE bounds | Gap (`MAJ-005`, `MIN-004`) | `§12.3` omits exact `/api/v1/health` / liveness/readiness paths and `10`-SSE-connection bound. |
| `SPEC-010 v1.1` | Provider endpoints & caps | Conflict (`CRIT-001`) | Python owns LGTM + `DeploymentAdapter` and `5 MiB` / `4`-concurrent bounds (`MIN-004`). |
| `SPEC-011 v1.1` | Secrets, `AES-256-GCM`, loopback ports | Gap (`MAJ-001`, `MAJ-002`, `MAJ-003`) | `compose.yaml` `postgres` port `5432:5432` is not `127.0.0.1`-bound; `§14.5` lacks `AES-256-GCM` decryption verification. |
| `SPEC-012 v1.1` | Smoke & restore testing | Gap (`MAJ-006`) | `§24` `OPS-AC-*` lacks a `Verification` column linking to `SPEC-012` / smoke tests. |

---

## 8. Recommended Corrections in Priority Order

1. **Resolve `CRIT-001`**: Update `§4.2`, `§4.3`, `§8.1`, `§9.1`, and `§15` to reflect `SPEC-005 v1.1 ADR-001` (Python AI Engine owns LGTM adapters and provider credentials; Go owns public API, `provider_configurations`, `services`, and `deployments`).
2. **Fix `MAJ-001` & `MAJ-002`**: Document both default SQLite (`sentinel_data`) and `postgres` profile (`postgres_data`) in `§5.1`/`§10.1`/`§14.3`, require `postgres` to be internal-only or `127.0.0.1`-bound (`§9.1`), and define concrete non-root `USER` and rootless Podman `:Z` rules (`§6.5`, `§22`).
3. **Close `MAJ-003` & `MAJ-004`**: Add `AES-256-GCM` credential decryption verification to `§14.5` restore tests, document `SENTINEL_ENCRYPTION_KEYS` rotation retention (`§8.4`), and specify startup reconciliation for crash-interrupted `RUNNING` investigations (`§11.3`).
4. **Clarify `MAJ-005` & `MAJ-006`**: Specify exact liveness/readiness endpoint paths and `200`/`503` semantics (`§12.3`), align `§21` with the root `compose.yaml`/`Containerfile` layout, and add a `Verification` column to `§24` (`OPS-AC-001`–`032`).
5. **Address `MIN-001`–`MIN-004` & `SUG-001`–`SUG-002`**: Document `host.containers.internal:host-gateway`, Alembic single-runner locking, atomic `pg_dump --single-transaction` backups, `SPEC-008`/`SPEC-010` resource defaults, log rotation, and mock-model CI smoke testing.

---

## 9. Confirmation of Review-Only Scope

- **No Compose files, Containerfiles, deployment scripts, or application code were created or modified.**
- **No approved specifications (`specs/spec1.md` through `specs/spec13.md`) were modified.**
- **Only this review artifact (`docs/reviews/SPEC-013-review.md`) was written.**
