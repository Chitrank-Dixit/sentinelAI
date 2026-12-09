# SPEC-015 Review: Configuration Management and Environment Strategy

## 1. Review Summary

- **Reviewed Document**: `specs/spec15.md` (v1.0 — Configuration Management and Environment Strategy; target path `docs/09-configuration/configuration-management-and-environment-strategy.md` does not exist in the workspace)
- **Reference Specifications & Runtime Files**: `specs/spec1.md` through `specs/spec14.md` (`v1.1` for `SPEC-005`–`SPEC-014`), `src/config.py`, `.env.example`, and `compose.yaml`
- **Documentation Discovery Note**: `AGENTS.md`, `SPECIFICATION_STATUS.md`, `DECISIONS_PENDING.md`, and `docs/09-configuration/configuration-management-and-environment-strategy.md` are not present in the repository; all specifications reside under `specs/spec1.md`–`specs/spec15.md`.
- **Scope**: Review-only architectural, security, and consistency audit. No configuration loaders, environment files, secrets, application code, or approved specifications were created or modified.

**Overall Assessment**: `SPEC-015` defines a comprehensive, security-conscious configuration framework with clear precedence rules (`§7.2`), strict secret isolation (`§15.4`, `§16`), explicit no-silent-fallback guarantees (`CFG-PR-007`, `§12.2`), and safe in-flight investigation configuration semantics (`§18.4`). However, it contains one critical ownership conflict with `SPEC-005 v1.1 ADR-001` and six major alignment/completeness gaps with `src/config.py`, `.env.example`, `SPEC-007`, and `§25` Traceability that should be resolved before implementation.

---

## 2. Overall Status

**`PASS WITH CHANGES`**

---

## 3. Critical Findings

### `CRIT-001` — Stale Go-vs-Python Observability Provider and Credential Ownership

- **Finding ID**: `CRIT-001`
- **Severity**: Critical
- **Section & Requirement ID**: `§10.1`, `§10.2`, `§13`, `§13.2`, `§22` (`CFG-AC-013`)
- **Explanation**: `§10.1` assigns *"Observability provider connections, Provider credentials, Provider query limits"* to Go, `§13` states *"The Go backend owns external observability provider configuration"*, `§13.2` mandates *"Credentials must not be copied into ... Python AI Engine configuration"*, and `CFG-AC-013` locks this in. This directly conflicts with `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, `SPEC-010 v1.1 §3.1`, `SPEC-011 v1.1 §3.2`, `SPEC-012 v1.1 §19`, `SPEC-013 v1.1 §4.3`, and `SPEC-014 v1.1 §5.2`, under which **Python AI Engine (`src/providers/`, `src/config.py`)** owns LGTM + `DeploymentAdapter` configuration, credential decryption/use, and telemetry queries, while Go (when active) owns the public `provider_configurations` management facade.
- **Why it matters**: Enforcing `§13.2` (*"Credentials must not be copied into Python AI Engine configuration"*) would prevent Python from authenticating to Loki, Prometheus, and Tempo.
- **Recommended Correction**: Update `§10.1`, `§10.2`, `§13`, `§13.2`, and `CFG-AC-013` to align with `SPEC-005 v1.1 ADR-001` (Python owns observability adapter execution and credential decryption/use; Go owns public `provider_configurations` metadata/facade when introduced).
- **Other Specification Change Required**: No — `SPEC-005` through `SPEC-014` (`v1.1`) are already aligned.

---

## 4. Major Findings

### `MAJ-001` — Environment Variable Prefix Conflict with `src/config.py` and `.env.example`

- **Finding ID**: `MAJ-001`
- **Severity**: Major
- **Section & Requirement ID**: `§9`, `§9.1`
- **Explanation**: `§9` specifies `SENTINEL_API_` (Go) and `SENTINEL_AI_` (Python) prefixes with examples like `SENTINEL_AI_ENV=development` and `SENTINEL_AI_PORT=8000`. In the existing codebase (`src/config.py` and `.env.example`), `AppConfig` uses `env_prefix="SENTINEL_"` and `env_nested_delimiter="__"` (e.g., `SENTINEL_APP_ENV`, `SENTINEL_PORT`, `SENTINEL_DATABASE__URL`, `SENTINEL_MODEL__PROVIDER`, `SENTINEL_OTEL__ENABLED`).
- **Why it matters**: Because `AppConfig` sets `extra="forbid"`, `SENTINEL_AI_*` variables are either ignored or rejected, breaking deployments configured from `§9` examples.
- **Recommended Correction**: Document the canonical `SENTINEL_` + `__` nested delimiter convention for Python `AppConfig` in `§9` (and reserve `SENTINEL_API_` for the future Go gateway if distinct).
- **Other Specification Change Required**: No.

### `MAJ-002` — `_FILE` Secret Loading and Dual-Source Rejection Not Specified for `AppConfig`

- **Finding ID**: `MAJ-002`
- **Severity**: Major
- **Section & Requirement ID**: `§7.2`, `§15.3`, `CFG-AC-009`
- **Explanation**: `§7.2` and `§15.3` require `*_FILE` secret-file support (e.g., `/run/secrets/...`) and recommend rejecting ambiguous dual configuration when both a direct secret env var and its `_FILE` counterpart are provided. Currently, `AppConfig` (`src/config.py`) has no `secrets_dir` or `*_FILE` resolver/conflict check.
- **Why it matters**: `CFG-AC-009` cannot be verified without a concrete `*_FILE` / `/run/secrets` resolution contract and explicit dual-source conflict rejection rule.
- **Recommended Correction**: Define the exact `*_FILE` suffix / `/run/secrets` loading rule and explicit `ValueError` conflict check in `§15.3` for `AppConfig`.
- **Other Specification Change Required**: No.

### `MAJ-003` — Environment Profile Enum Validation Missing in `AppConfig`

- **Finding ID**: `MAJ-003`
- **Severity**: Major
- **Section & Requirement ID**: `§6.5`, `CFG-AC-002`
- **Explanation**: `§6.5` lists `development`, `test`, `evaluation`, and `production` and requires services to *"reject unsupported environment values"*, whereas `AppConfig.app_env` (`src/config.py:109`) is currently an unconstrained `str` (and tests in `tests/test_spec013_ops.py` also use `"staging"`).
- **Why it matters**: Unvalidated `app_env` strings allow typos (e.g. `dev` or `prod-local`) to bypass environment-specific checks.
- **Recommended Correction**: Define the exact allowed `AppEnvironment` values (`development`, `test`, `evaluation`, `staging`, `production`) in `§6.5` and require enum validation on `app_env`.
- **Other Specification Change Required**: No.

### `MAJ-004` — Non-Secret Configuration Fingerprinting Lacks Persistence Target

- **Finding ID**: `MAJ-004`
- **Severity**: Major
- **Section & Requirement ID**: `§12.4`, `§18.4`, `§18.5`, `CFG-AC-018`
- **Explanation**: `§12.4`, `§18.4`, `§18.5`, and `CFG-AC-018` require associating a non-secret configuration version/fingerprint with each investigation. Currently, `InvestigationState` (`SPEC-007` / `src/schemas/investigation.py`) has no `config_fingerprint` field.
- **Why it matters**: Without specifying where the fingerprint is stored and how it is computed (excluding `SecretStr` fields), `CFG-AC-018` is ambiguous.
- **Recommended Correction**: Specify the canonical SHA-256 non-secret fingerprint computation in `§18.5` and record where it is persisted (e.g., `InvestigationState.config_fingerprint` or `AuditEvent` / execution metadata).
- **Other Specification Change Required**: Yes — `SPEC-007` (`InvestigationState`) if `config_fingerprint` is added to the investigation state contract.

### `MAJ-005` — Recommended Repository Structure Mismatches Actual Project Layout

- **Finding ID**: `MAJ-005`
- **Severity**: Major
- **Section & Requirement ID**: `§8.2`, `§20`
- **Explanation**: `§8.2` and `§20` propose `config/examples/*.yaml`, `backend/internal/config/`, `ai-engine/app/config/`, and `frontend/src/lib/config/`, whereas the repository uses root `.env.example`, `src/config.py`, and `frontend/`.
- **Why it matters**: Implementers need clear paths matching the active `src/` + root `.env.example` layout.
- **Recommended Correction**: Align `§8.2` and `§20` with `src/config.py`, `.env.example`, `config/schemas/configuration.schema.json`, and `frontend/` (marking `backend/` as planned Go control-plane).
- **Other Specification Change Required**: No.

### `MAJ-006` — `CFG-AC` Table Lacks `Owner` and `Verification` Columns

- **Finding ID**: `MAJ-006`
- **Severity**: Major
- **Section & Requirement ID**: `§22` (`CFG-AC-001`–`027`), `§25`
- **Explanation**: `§22` contains only `ID` and `Acceptance criterion` columns, omitting `Owner` and `Verification` columns required by `§25` Traceability.
- **Why it matters**: Reduces Gate 3 QA traceability across `CFG-AC-001`–`027`.
- **Recommended Correction**: Add `Owner` and `Verification` columns to `§22`.
- **Other Specification Change Required**: No.

---

## 5. Minor Findings

### `MIN-001` — Clarify YAML Configuration File Support vs. Environment Variables

- **Finding ID**: `MIN-001`
- **Severity**: Minor
- **Section & Requirement ID**: `§8.1`, `§23` (`CFG-OD-001`)
- **Explanation**: `§8.1` recommends YAML files for human-maintained configuration, whereas `AppConfig` (`pydantic_settings`) currently loads `.env` / environment variables without a YAML loader.
- **Why it matters**: Clarifies whether YAML file loading (`YamlConfigSettingsSource`) is required for MVP or optional alongside `.env.example`.
- **Recommended Correction**: Clarify in `§8.1` / `CFG-OD-001` that `.env` + environment variables are the primary MVP source, with optional YAML support when configured.
- **Other Specification Change Required**: No.

### `MIN-002` — Database Connection Pool Settings Missing from `DatabaseConfig`

- **Finding ID**: `MIN-002`
- **Severity**: Minor
- **Section & Requirement ID**: `§11`, `§11.2`
- **Explanation**: `§11` and `§11.2` require bounded connection pool configuration (`pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`), while `DatabaseConfig` (`src/config.py`) currently only models `url` and `echo`.
- **Why it matters**: Pool limits are needed for PostgreSQL (`--profile postgres`) resource control (`SPEC-013`).
- **Recommended Correction**: Note SQLite vs. PostgreSQL pool applicability in `§11.2` (since SQLite `:memory:`/`aiosqlite` does not use standard `QueuePool` sizing in the same way as PostgreSQL).
- **Other Specification Change Required**: No.

### `MIN-003` — Cross-Reference `SENTINEL_ENCRYPTION_KEYS` Multi-Key Rotation

- **Finding ID**: `MIN-003`
- **Severity**: Minor
- **Section & Requirement ID**: `§15.6`
- **Explanation**: `§15.6` references `SPEC-011` for encryption key rotation, but should also cross-reference `SENTINEL_ENCRYPTION_KEYS` (`SPEC-013 v1.1 §8.4`) for retaining retired `key_id`s across backup windows.
- **Why it matters**: Keeps key-rotation configuration consistent across `SPEC-011`, `SPEC-013`, and `SPEC-015`.
- **Recommended Correction**: Reference `SENTINEL_ENCRYPTION_KEYS` in `§15.6`.
- **Other Specification Change Required**: No.

---

## 6. Suggestions

### `SUG-001` — Auto-Generate JSON Schema and Configuration Reference from `AppConfig`

- **Finding ID**: `SUG-001`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§17.4`, `§19`, `CFG-OD-011`
- **Explanation**: `AppConfig.model_json_schema()` can automatically generate `config/schemas/configuration.schema.json` and validate `docs/configuration-reference.md` in CI (`pytest`).
- **Why it matters**: Prevents configuration documentation drift (`§21.4`).
- **Recommended Correction**: Recommend `AppConfig.model_json_schema()` generation in `§17.4` / `§19`.
- **Other Specification Change Required**: No.

### `SUG-002` — Document Frontend Server-Side vs. Browser-Side API URL Split

- **Finding ID**: `SUG-002`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§16.3`
- **Explanation**: `compose.yaml` already distinguishes server-side `API_INTERNAL_URL=http://app:8000` from browser-side `NEXT_PUBLIC_API_BASE_URL`.
- **Why it matters**: Directly illustrates `§16.3`'s runtime server-side vs. browser-visible separation.
- **Recommended Correction**: Reference `API_INTERNAL_URL` vs. `NEXT_PUBLIC_API_BASE_URL` in `§16.3`.
- **Other Specification Change Required**: No.

---

## 7. Cross-Specification Consistency Findings

| Spec | Area | Consistency Status | Notes |
|---|---|---|---|
| `SPEC-005 v1.1` | Service ownership (`ADR-001`) | **Conflict (`CRIT-001`)** | `§10.1`, `§13`, `§13.2`, `CFG-AC-013` assign observability provider config & credentials to Go instead of Python. |
| `SPEC-006` | Execution budgets & in-flight state | Consistent | `§14` and `§18.4` align with `ExecutionLimits` and bounded LangGraph execution. |
| `SPEC-007` | Investigation metadata | Gap (`MAJ-004`) | `InvestigationState` lacks `config_fingerprint` required by `§18.5` / `CFG-AC-018`. |
| `SPEC-010 v1.1` | Observability provider config | **Conflict (`CRIT-001`)** | Python owns LGTM + `DeploymentAdapter` execution and credential decryption. |
| `SPEC-011 v1.1` | Secrets, auth, audit | Consistent (`MIN-003`) | Fail-closed non-dev security, `NEXT_PUBLIC_*` restrictions, and auditability align; add `SENTINEL_ENCRYPTION_KEYS` ref. |
| `SPEC-013 v1.1` | Compose profiles, `.env.example`, secrets | Partial (`MAJ-001`, `MAJ-002`) | `§9` prefixes conflict with `SENTINEL_` in `.env.example` & `src/config.py`; `*_FILE` secret loading needs `AppConfig` contract. |
| `SPEC-014 v1.1` | OTel config | Consistent | `§5.7` aligns with `OtelConfig` (`SENTINEL_OTEL__*`). |

---

## 8. Recommended Corrections in Priority Order

1. **Resolve `CRIT-001`**: Update `§10.1`, `§10.2`, `§13`, `§13.2`, and `CFG-AC-013` to reflect Python AI Engine ownership of observability provider adapters and credential decryption/use (`SPEC-005 v1.1 ADR-001`).
2. **Fix `MAJ-001` & `MAJ-003`**: Align `§9` prefixes with `SENTINEL_` + `__` nested delimiter (`src/config.py`, `.env.example`) and define exact `AppEnvironment` enum values in `§6.5`.
3. **Define `_FILE` Secret & Fingerprint Contracts (`MAJ-002`, `MAJ-004`)**: Specify `*_FILE` / `/run/secrets` precedence + dual-source conflict rejection in `§15.3`, and specify non-secret `config_fingerprint` calculation + persistence target in `§18.5`.
4. **Align Structure & Traceability (`MAJ-005`, `MAJ-006`)**: Update `§8.2`/`§20` to match `src/config.py` + `.env.example`, and add `Owner` and `Verification` columns to `§22` (`CFG-AC-001`–`027`).
5. **Address `MIN-001`–`MIN-003` & `SUG-001`–`SUG-002`**: Clarify `.env` vs. YAML priority, PostgreSQL pool bounds, `SENTINEL_ENCRYPTION_KEYS`, `AppConfig.model_json_schema()` generation, and `API_INTERNAL_URL` vs. `NEXT_PUBLIC_API_BASE_URL`.

---

## 9. Confirmation of Review-Only Scope

- **No configuration loaders, environment files, secrets, or application files were created or modified.**
- **No approved specifications (`specs/spec1.md` through `specs/spec15.md`) were modified.**
- **Only this review artifact (`docs/reviews/SPEC-015-review.md`) was written.**
