# SPEC-012 Review: Testing Strategy and AI Evaluation Framework

## 1. Review Summary

- **Reviewed Document**: `specs/spec12.md` (v1.0 — Testing Strategy and AI Evaluation Framework; requested path `docs/07-testing/testing-strategy-and-ai-evaluation.md` does not exist in the repository)
- **Reference Specifications**: `specs/spec1.md` through `specs/spec11.md` (including `v1.1` revisions for `SPEC-005` through `SPEC-011`) and existing evaluation contracts in `src/schemas/evaluation.py`
- **Documentation Discovery Note**: `AGENTS.md`, `SPECIFICATION_STATUS.md`, `DECISIONS_PENDING.md`, and `docs/07-testing/testing-strategy-and-ai-evaluation.md` are not present in the workspace; all specification documents reside under `specs/spec1.md`–`specs/spec12.md`.
- **Scope**: Review-only specification audit. No implementation code, test files, or approved specifications were created or modified.

**Overall Assessment**: `SPEC-012` establishes a well-structured, practical testing and AI evaluation framework aligned with SentinelAI's local-first Podman architecture. It cleanly separates deterministic CI testing (Profiles A–C) from live/evaluative AI benchmarking (Profile D), enforces ground-truth isolation (`TEST-PR-004`), and requires fair evaluation of inconclusive outcomes (`TEST-PR-005`). However, it contains one critical data-contract gap with `SPEC-007` / `src/schemas/evaluation.py` and several cross-specification ownership and repository-layout mismatches with `SPEC-005 v1.1`–`SPEC-011 v1.1` that must be resolved before implementation.

---

## 2. Overall Status

**`PASS WITH CHANGES`**

---

## 3. Critical Findings

### `CRIT-001` — Evaluation Metrics and Version Provenance Cannot Be Computed from Current Data Contracts

- **Finding ID**: `CRIT-001`
- **Severity**: Critical
- **Section & Requirement ID**: `§9.1`, `§10.1–§10.4`, `§11`, `§18`, `TEST-AC-018`, `TEST-AC-019`
- **Explanation**: `SPEC-012` requires calculating and reporting `Evidence Precision` (`§10.2`, `§11`), `Unsupported Material Claim Rate` (`§10.4`, `§11`), `Valid Evidence Reference Rate` (`§10.4`, `§11`), `Root-Cause Accuracy` (`§10.1`, `§11`), and run provenance (`dataset_version`, `model/provider`, `prompt_version`, `workflow_version`, duration/tokens in `§18` and `TEST-AC-018`/`TEST-AC-019`). However, the existing evaluation data contract in `src/schemas/evaluation.py` (`SPEC-007`) defines only:
  - `EvaluationMetrics`: `evidence_recall`, `keyword_match_ratio`, `status_matched`, `inconclusive_matched`
  - `SyntheticScenario`: `scenario_id`, `name`, `incident`, `telemetry_items`, `expected_status`, `expected_evidence_ids`, `expected_root_cause_keywords`, `expect_inconclusive`
  - `EvaluationResult`: `scenario_id`, `investigation_id`, `passed`, `metrics`, `notes`, `evaluated_at`
  `EvaluationMetrics` lacks `evidence_precision`, `unsupported_claim_rate`, `valid_evidence_reference_rate`, `root_cause_accuracy`, `duration_seconds`, and `total_tokens`; `SyntheticScenario` lacks `dataset_version`, `distractor_signals`, `contradicting_signals`, `expected_hypotheses`, `difficulty`, and `tags`; `EvaluationResult` lacks `dataset_version`, `model_name`, `prompt_version`, and `workflow_version`.
- **Why it matters**: `TEST-AC-018` and `TEST-AC-019` cannot be implemented or verified against the existing Pydantic v2 schemas without either extending `SPEC-007` (`src/schemas/evaluation.py`) or scoping `SPEC-012` MVP targets to the currently modeled fields.
- **Recommended Correction**: Explicitly define the required schema extensions for `SPEC-007` (`SyntheticScenario`, `EvaluationMetrics`, `EvaluationResult`) in `SPEC-012` (or mark those metrics as post-MVP until `SPEC-007` is updated), and map each `§11` metric directly to a concrete field and formula.
- **Other Specification Change Required**: Yes — `SPEC-007` (`src/schemas/evaluation.py`) must be updated to add the missing metric, scenario, and version-provenance fields.

---

## 4. Major Findings

### `MAJ-001` — Stale Go-vs-Python Observability and Internal API Ownership

- **Finding ID**: `MAJ-001`
- **Severity**: Major
- **Section & Requirement ID**: `§5.3`, `§5.4`, `§16.2`, `§19`
- **Explanation**: `§5.3` lists *"Python-to-Go evidence retrieval"*, `§5.4` lists *"Python-to-Go internal APIs"* for evidence, and `§19` assigns *"Observability adapter tests | Go backend"*. This conflicts with `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, `SPEC-010 v1.1 §3.1`, and `SPEC-011 v1.1 §3.2`, under which **Python (`src/providers/`)** owns LGTM observability adapters, query validation, and evidence normalization, while Go (when introduced) owns `provider_configurations`, `services`, and `deployments`.
- **Why it matters**: Implementers and QA engineers following `§5.3`/`§5.4`/`§19` would target non-existent Go evidence endpoints and misassign ownership of LGTM adapter test suites.
- **Recommended Correction**: Update `§5.3`, `§5.4`, `§16.2`, and `§19` to reflect that Python owns observability adapter tests (`Loki`, `Prometheus`, `Tempo`, `DeploymentAdapter`) and Go-to-Python / Python-to-Go internal APIs cover investigation lifecycle triggers and configuration/deployment lookups rather than raw evidence retrieval.
- **Other Specification Change Required**: No — `SPEC-005`, `SPEC-008`, `SPEC-010`, and `SPEC-011` (`v1.1`) are already aligned.

### `MAJ-002` — Unspecified Scoring Method for Semantic `Root-Cause Accuracy` and `Unsupported Claim Rate`

- **Finding ID**: `MAJ-002`
- **Severity**: Major
- **Section & Requirement ID**: `§10.1`, `§10.4`, `§11`
- **Explanation**: `§10.1` requires scoring *"Semantically equivalent explanations"* as pass/partial/fail, and `§10.4` requires measuring *"Unsupported material claim rate"* (`<= 10%`), without specifying whether the evaluator uses deterministic rules (e.g., `keyword_match_ratio` + `validate_investigation_integrity` dangling-ID check) or an LLM-as-a-judge.
- **Why it matters**: Unspecified semantic scoring leads to non-reproducible evaluation results, uncalibrated judge bias, and ambiguity about whether `§11` gates run deterministically in CI.
- **Recommended Correction**: Define the deterministic MVP scoring rule (`keyword_match_ratio` + `status_matched` + `inconclusive_matched` + deterministic evidence-ID reference validation) and, if LLM-as-a-judge is permitted in Profile D, require pinning the judge model/prompt version and reporting judge-version metadata.
- **Other Specification Change Required**: No.

### `MAJ-003` — Small-Dataset Denominator Mismatch in `§11` Percentage Thresholds

- **Finding ID**: `MAJ-003`
- **Severity**: Major
- **Section & Requirement ID**: `§9.2`, `§11`, `TEST-AC-015`
- **Explanation**: `§9.2` and `TEST-AC-015` mandate `>= 15` scenarios for the initial synthetic dataset, while `§11` specifies percentage thresholds such as `>= 98%` (`Valid evidence reference rate`) and `>= 90%` (`Correct inconclusive handling`). On a 15-scenario dataset, a single failure is `6.7%` (making `>= 98%` mathematically equivalent to `100%`), and if only 1–2 scenarios are inconclusive, a single failure yields `0%` or `50%`.
- **Why it matters**: Percentage gates without denominator rules create brittle or unreachable pass/fail criteria on small initial datasets.
- **Recommended Correction**: Express `§11` initial targets with explicit minimum denominators or pass counts (e.g., `100%` for deterministic invariants like `Valid evidence reference rate`, `>= 12/15` for `Root-cause accuracy`, and `>= 3` inconclusive scenarios in the initial 15-scenario suite so `>= 90%` or `3/3` is well-defined).
- **Other Specification Change Required**: No.

### `MAJ-004` — Recommended Repository Structure Mismatches Actual Project Layout

- **Finding ID**: `MAJ-004`
- **Severity**: Major
- **Section & Requirement ID**: `§17`
- **Explanation**: `§17` prescribes directories `backend/`, `ai-engine/tests/`, and `tests/evaluation/`, whereas the actual workspace uses root-level `src/`, `tests/`, `frontend/tests/`, and `contracts/`.
- **Why it matters**: Test discovery, CI commands, and `§19` ownership mapping become confusing when the spec's canonical paths do not match the repository.
- **Recommended Correction**: Align `§17` with the current repository layout (`src/`, `tests/`, `frontend/tests/`, `contracts/`) and clearly mark `backend/` Go test paths as planned/future when the Go control-plane service is introduced.
- **Other Specification Change Required**: No.

### `MAJ-005` — Performance Targets Lack Concrete Load, Concurrency, and Resource Bounds

- **Finding ID**: `MAJ-005`
- **Severity**: Major
- **Section & Requirement ID**: `§14.1–§14.4`, `TEST-AC-022`
- **Explanation**: `§14.1` repeats the `500 ms` API p95 target from `SPEC-002`, but `§14.2–§14.4` reference *"normal single-investigation workload"* and memory/SSE stability without concrete pass/fail thresholds (unlike `SPEC-008 v1.1 §14.4` which specifies `10` concurrent SSE connections and `SPEC-010 v1.1 §14.1` which specifies a `5 MiB` response cap and `4` concurrent provider requests).
- **Why it matters**: `TEST-AC-022` cannot be objectively passed or failed without explicit concurrency, payload size, and memory-growth bounds.
- **Recommended Correction**: Cross-reference `SPEC-008 v1.1 §14.4` (`10` concurrent SSE connections) and `SPEC-010 v1.1 §14.1` (`5 MiB` cap, `4` concurrent provider requests), and define a measurable memory-growth threshold for `§14.3` (e.g., bounded RSS growth across `N` sequential investigations).
- **Other Specification Change Required**: No.

### `MAJ-006` — Missing Explicit Verification Mapping for `SPEC-011 v1.1` Security Controls

- **Finding ID**: `MAJ-006`
- **Severity**: Major
- **Section & Requirement ID**: `§13`, `§16.1`, `TEST-AC-021`, `TEST-AC-024`
- **Explanation**: `§13` covers SQL injection, prompt injection, and secret-redaction checks, but omits explicit test requirements for key `SPEC-011 v1.1` controls: `/api/v1/auth/*` session rotation and expiry, `AES-256-GCM` at-rest secret encryption, `RateLimitMiddleware` (`429` responses), CORS allowlist enforcement, and `127.0.0.1` loopback port binding in `compose.yaml`.
- **Why it matters**: Critical authentication, encryption, and network-isolation controls from `SPEC-011 v1.1` could ship without regression test coverage.
- **Recommended Correction**: Add explicit test cases in `§13` and `TEST-AC-021` covering session auth/CSRF, `AES-256-GCM` encryption/key-rotation behavior, rate-limiting (`429`), CORS allowlists, and container loopback binding checks.
- **Other Specification Change Required**: No.

---

## 5. Minor Findings

### `MIN-001` — Profile D Evaluation Cadence and Cost Controls Need Clarification

- **Finding ID**: `MIN-001`
- **Severity**: Minor
- **Section & Requirement ID**: `§4.1`, `§16.3`
- **Explanation**: `§4.1` defines Profile D (live/evaluative LLM) and `§16.3` describes release/evaluation gates, but does not explicitly state that Profile A/B PR CI must use `DeterministicMockModelClient` (`TEST-AC-003`) while Profile D runs on a nightly or pre-release schedule against a pinned model.
- **Why it matters**: Prevents accidental live-LLM calls and flaky/costly CI runs on every pull request.
- **Recommended Correction**: State explicitly in `§4.1` and `§16.1`/`§16.3` that PR CI uses Profile A/B with deterministic mock LLM clients and Profile D is reserved for scheduled/release evaluation.
- **Other Specification Change Required**: No.

### `MIN-002` — Missing `DeploymentAdapter` Coverage in Observability Testing

- **Finding ID**: `MIN-002`
- **Severity**: Minor
- **Section & Requirement ID**: `§7.4`
- **Explanation**: `§7` specifies adapter tests for Loki (`§7.1`), Prometheus (`§7.2`), and Tempo (`§7.3`), but omits `DeploymentAdapter` (`SPEC-010 v1.1 §10.2`, `OBS-AC-023`).
- **Why it matters**: Deployment correlation is a core root-cause signal in SentinelAI and needs explicit adapter test coverage.
- **Recommended Correction**: Add a `§7.4` (or `§7.5`) subsection covering `DeploymentAdapter` fixture tests and failure/empty-result handling.
- **Other Specification Change Required**: No.

### `MIN-003` — Frontend PR Gates Omit TypeScript Typechecking and Production Build

- **Finding ID**: `MIN-003`
- **Severity**: Minor
- **Section & Requirement ID**: `§6.3`, `§16.1`
- **Explanation**: `§6.3` and `§16.1` specify unit, component, E2E, and accessibility tests for the Next.js frontend, but omit `tsc --noEmit` and `next build` verification.
- **Why it matters**: Type errors and Next.js App Router build/SSR issues can slip past component unit tests.
- **Recommended Correction**: Add `tsc --noEmit` and `next build` to `§16.1` PR/merge frontend checks.
- **Other Specification Change Required**: No.

### `MIN-004` — `TEST-AC` Table Lacks a Verification Method Column

- **Finding ID**: `MIN-004`
- **Severity**: Minor
- **Section & Requirement ID**: `§20` (`TEST-AC-001`–`TEST-AC-027`)
- **Explanation**: Unlike `SPEC-006` through `SPEC-011`, `SPEC-012 §20` contains only `ID` and `Acceptance criterion` columns and omits a `Verification` column mapping each criterion to a specific test layer, profile, or command.
- **Why it matters**: Reduces traceability during Gate 3 QA and Gate 4 review.
- **Recommended Correction**: Add a `Verification` column to `§20` mapping each `TEST-AC-*` row to its target profile (`A`–`D`) and test suite.
- **Other Specification Change Required**: No.

---

## 6. Suggestions

### `SUG-001` — Record Inference `seed` Alongside `temperature=0.0`

- **Finding ID**: `SUG-001`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§12.2`
- **Explanation**: `§12.2` recommends pinning model version and `temperature=0.0` for evaluation runs. Recording `seed` (where supported by Ollama or OpenAI-compatible providers) further reduces variance across Profile D runs.
- **Why it matters**: Improves run-to-run comparability during regression analysis.
- **Recommended Correction**: Add `seed` (optional/when supported) to recorded evaluation run parameters in `§12.2` and `§18`.
- **Other Specification Change Required**: No.

### `SUG-002` — Mandate Containerized Test Execution via Podman

- **Finding ID**: `SUG-002`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§16.1`
- **Explanation**: `§16.1` lists CI stages without explicitly referencing `podman compose run --rm` execution.
- **Why it matters**: Aligns `SPEC-012` directly with the project's Universal Python/Podman engineering standard.
- **Recommended Correction**: Note in `§16.1` that all Python, frontend, and integration test suites execute inside Podman containers.
- **Other Specification Change Required**: No.

### `SUG-003` — Include `timeout_seconds` and `expected_provider_errors` in `SyntheticScenario`

- **Finding ID**: `SUG-003`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§9.1`
- **Explanation**: `§9.1` defines scenario metadata for logs/metrics/traces and expected root causes, but does not explicitly include fault-injection fields for partial provider outages.
- **Why it matters**: Enables deterministic evaluation of partial-provider-failure scenarios (`SPEC-010`, `SPEC-012 §8.4`).
- **Recommended Correction**: Add optional `timeout_seconds` and `expected_provider_errors` fields to `SyntheticScenario` design in `§9.1`.
- **Other Specification Change Required**: Yes (if adopted into `SPEC-007` / `src/schemas/evaluation.py`).

---

## 7. Cross-Specification Consistency Findings

| Spec | Area | Consistency Status | Notes |
| --- | --- | --- | --- |
| `SPEC-001` / `SPEC-002` | Local-first, 500 ms API p95, synthetic eval | Consistent | Matches local-first scope; `§14.1` aligns with `500 ms` API p95. |
| `SPEC-004` | PostgreSQL schema & checkpointing | Consistent | Covers migration up/down, foreign keys, and LangGraph checkpoint recovery (`§5.5`, `§8.3`). |
| `SPEC-005 v1.1` | Service ownership (`ADR-001`) | **Conflict (`MAJ-001`)** | `SPEC-012 §5.3`, `§5.4`, `§19` still attribute observability evidence retrieval/adapter tests to Go instead of Python. |
| `SPEC-006` | LangGraph workflow, cancellation, state | Consistent | Covers node transitions, checkpoint resume, cancellation, and `DeterministicMockModelClient`. |
| `SPEC-007` | Evidence, Hypothesis, RCA, Evaluation schemas | **Conflict (`CRIT-001`)** | `src/schemas/evaluation.py` lacks fields needed for `evidence_precision`, `unsupported_claim_rate`, `valid_evidence_reference_rate`, and version provenance. |
| `SPEC-008 v1.1` | API & SSE contracts, concurrency caps | Partial (`MAJ-001`, `MAJ-005`) | SSE replay/keepalive covered; `§14` should reference `SPEC-008 v1.1 §14.4` (`10` concurrent SSE connections). |
| `SPEC-009` | Frontend architecture & UI states | Minor gap (`MIN-003`) | Covers unit, component, E2E, and accessibility; should add `tsc --noEmit` and `next build`. |
| `SPEC-010 v1.1` | LGTM adapters, resource caps, deployments | Partial (`MAJ-001`, `MIN-002`) | Python owns adapters; `§7` should add `DeploymentAdapter` tests (`OBS-AC-023`). |
| `SPEC-011 v1.1` | Auth, AES-256-GCM, rate limit, CORS, loopback | Gap (`MAJ-006`) | `§13` omits tests for auth session rotation, at-rest secret encryption, `429` rate limiting, CORS, and `127.0.0.1` binding. |

---

## 8. Recommended Corrections in Priority Order

1. **Resolve `CRIT-001`**: Extend `SPEC-007` (`src/schemas/evaluation.py`) with `evidence_precision`, `unsupported_claim_rate`, `valid_evidence_reference_rate`, `dataset_version`, `model_name`, `prompt_version`, `workflow_version`, and scenario distractor/rubric fields—or scope `SPEC-012 §11` MVP gates to currently modeled metrics.
2. **Fix `MAJ-001`**: Update `§5.3`, `§5.4`, `§16.2`, and `§19` so observability adapter ownership and testing align with `SPEC-005 v1.1 ADR-001` and `SPEC-010 v1.1` (Python owns LGTM + `DeploymentAdapter`).
3. **Clarify `MAJ-002` & `MAJ-003`**: Define deterministic MVP scoring formulas for `Root-Cause Accuracy` and `Unsupported Material Claim Rate`, and adjust `§11` percentage thresholds for a 15-scenario denominator.
4. **Update `MAJ-004`**: Align `§17` repository structure with `src/`, `tests/`, `frontend/tests/`, and `contracts/` (marking Go paths as planned).
5. **Tighten `MAJ-005` & `MAJ-006`**: Add concrete concurrency/memory thresholds (`10` SSE connections, `5 MiB` provider cap, bounded RSS) in `§14`, and add `SPEC-011 v1.1` auth, encryption, rate-limit, CORS, and loopback-binding tests in `§13`.
6. **Address `MIN-001`–`MIN-004` & `SUG-001`–`SUG-003`**: Clarify PR-vs-nightly Profile D cadence, add `DeploymentAdapter` (`§7.4`), add `tsc --noEmit` + `next build` (`§16.1`), add a `Verification` column to `§20`, and record `seed` / Podman execution / fault-injection fields.

---

## 9. Confirmation of Review-Only Scope

- **No implementation files, test suites, or configuration files were created or modified.**
- **No approved specifications (`specs/spec1.md` through `specs/spec12.md`) were modified.**
- **Only this review artifact (`docs/reviews/SPEC-012-review.md`) was written.**
