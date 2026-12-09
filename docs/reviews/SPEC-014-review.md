# SPEC-014 Review: Internal Observability and Monitoring Architecture

## 1. Review Summary

- **Reviewed Document**: `specs/spec14.md` (v1.0 — Internal Observability and Monitoring Architecture; target path `docs/08-observability/internal-observability-and-monitoring.md` does not exist in the workspace)
- **Reference Specifications & Runtime Files**: `specs/spec1.md` through `specs/spec13.md` (`v1.1` for `SPEC-005`–`SPEC-013`), `src/logging_config.py`, and `src/api/spec008_routes.py`
- **Documentation Discovery Note**: `AGENTS.md`, `SPECIFICATION_STATUS.md`, `DECISIONS_PENDING.md`, and `docs/08-observability/internal-observability-and-monitoring.md` are not present in the repository; all specifications reside under `specs/spec1.md`–`specs/spec14.md`.
- **Scope**: Review-only architectural, security, and testability audit. No application code, Grafana dashboards, OTel configurations, or approved specifications were created or modified.

**Overall Assessment**: `SPEC-014` establishes a disciplined internal observability design that cleanly distinguishes SentinelAI's own telemetry from customer telemetry (`§1`, `§21`), enforces strict secret/prompt protection (`OBS-PR-006`, `§6.4`, `§14`), prevents high-cardinality metric explosions (`§7.8`), requires terminal-outcome granularity (`§7.4`), and keeps telemetry export non-blocking (`OBS-PR-008`, `§15`). However, it contains one critical ownership conflict with `SPEC-005 v1.1 ADR-001` and six major gaps around concrete metric/label contracts, missing investigation lifecycle states (`WAITING_FOR_REVIEW`, `PAUSED`), missing `DeploymentAdapter` metrics, internal-vs-customer LGTM stream isolation, `JsonLogFormatter` / probe alignment, and `OBS-AC` verification traceability.

---

## 2. Overall Status

**`PASS WITH CHANGES`**

---

## 3. Critical Findings

### `CRIT-001` — Stale Go-vs-Python Observability Provider Ownership and Trace Flow

- **Finding ID**: `CRIT-001`
- **Severity**: Critical
- **Section & Requirement ID**: `§5.1`, `§5.2`, `§8.1`, `§12.2`, `§17.1`, `§17.2`, `§19` (`OBS-AC-004`, `OBS-AC-008`)
- **Explanation**: `§5.1` (`B[Go Backend] --> E[Observability Providers]`), `§5.2` (*"Go backend | API, domain operations, dispatch, provider adapters"*), and `§8.1` (`Investigator node -> Go evidence API -> Observability provider`) assign observability provider adapters and evidence retrieval to the Go backend. This directly conflicts with `SPEC-005 v1.1 ADR-001`, `SPEC-008 v1.1 §9.2`, `SPEC-010 v1.1 §3.1`, `SPEC-011 v1.1 §3.2`, `SPEC-012 v1.1 §19`, and `SPEC-013 v1.1 §4.3`, under which the **Python AI Engine (`src/providers/`)** owns Loki, Prometheus, Tempo, and `DeploymentAdapter` queries and normalization.
- **Why it matters**: Tracing propagation (`§8.1`), provider adapter metrics (`§7.6`), and dashboard ownership (`§12.2` vs `§12.3`) would target non-existent Go evidence endpoints and omit Python's actual `src/providers/` spans and metrics.
- **Recommended Correction**: Update `§5.1`, `§5.2`, `§8.1`, `§12.2`/`§12.3`, and `§19` to reflect `SPEC-005 v1.1 ADR-001`: Python AI Engine owns observability provider adapter instrumentation and executes queries directly against observability providers.
- **Other Specification Change Required**: No — `SPEC-005` through `SPEC-013` (`v1.1`) are already aligned.

---

## 4. Major Findings

### `MAJ-001` — Missing Canonical Metric Names, Instrument Types, Units, and Export Mechanism

- **Finding ID**: `MAJ-001`
- **Severity**: Major
- **Section & Requirement ID**: `§5.3`, `§7.2–§7.8`, `§12`, `OBS-AC-004`–`007`, `OBS-AC-020`
- **Explanation**: `§12` requires dashboards to *"use metrics and labels defined by the instrumentation contract rather than relying on ad hoc queries"*, yet `§7.2–§7.7` list only conceptual bullet points without canonical OpenTelemetry metric names, instrument types (`Counter`, `Histogram`, `UpDownCounter`), units (`s`, `ms`, `By`), or bounded label sets. Furthermore, `§5.3` specifies OTLP push export while the current FastAPI app exposes `/api/v1/metrics` returning JSON counts.
- **Why it matters**: Without canonical metric names, types, and label schemas, dashboards (`§12`), alerts (`§13`), and contract tests (`§17.1`) cannot be implemented consistently.
- **Recommended Correction**: Add a canonical metric contract table in `§7` (name, OTel instrument type, unit, bounded attributes) and clarify MVP export vs. `/metrics` scrape support.
- **Other Specification Change Required**: No.

### `MAJ-002` — Incomplete Investigation Lifecycle States in `§7.4` and `§12.4`

- **Finding ID**: `MAJ-002`
- **Severity**: Major
- **Section & Requirement ID**: `§7.4`, `§12.4`, `OBS-AC-005`
- **Explanation**: `§7.4` lists `created`, `queued`, `running`, `completed`, `inconclusive`, `failed`, and `cancelled`, omitting `waiting_for_review` (`SPEC-006`) and `paused` (`SPEC-006`, `SPEC-013 v1.1 §11.3` graceful shutdown and startup reconciliation).
- **Why it matters**: Investigations paused during shutdown or awaiting human review (`WAITING_FOR_REVIEW`) would be invisible or miscounted in operational metrics and dashboards.
- **Recommended Correction**: Add `waiting_for_review` and `paused` to `§7.4` state metrics and `§12.4` Investigation Operations dashboard.
- **Other Specification Change Required**: No.

### `MAJ-003` — Missing `DeploymentAdapter` in Observability Provider Metrics

- **Finding ID**: `MAJ-003`
- **Severity**: Major
- **Section & Requirement ID**: `§7.6`, `OBS-AC-007`
- **Explanation**: `§7.6` specifies adapter metrics for *"Loki, Prometheus, and Tempo adapters"*, omitting `DeploymentAdapter` (`SPEC-010 v1.1 §10.2`, `SPEC-012 v1.1 §7.4`).
- **Why it matters**: Deployment correlation queries share the same empty-vs-failure semantics (`OBS-AC-007`) and require uniform instrumentation.
- **Recommended Correction**: Include `deployment` alongside `loki`, `prometheus`, and `tempo` in `§7.6`.
- **Other Specification Change Required**: No.

### `MAJ-004` — Internal LGTM Telemetry vs. Customer/Synthetic Telemetry Isolation

- **Finding ID**: `MAJ-004`
- **Severity**: Major
- **Section & Requirement ID**: `§5.3`, `§14`, `§16`
- **Explanation**: `§5.3` and `§16` note that the local MVP uses Grafana, Prometheus, Loki, Tempo, and OTel Collector (`SPEC-013` `observability`/`full` profile) — the same LGTM stack used for synthetic customer telemetry in local Compose. `SPEC-014` does not require explicit stream/label separation (e.g., `service_namespace="sentinelai-internal"`) to prevent SentinelAI's own internal logs/traces from being retrieved by an investigation querying the local LGTM stack.
- **Why it matters**: Without stream/label isolation, an investigation querying Loki or Tempo could accidentally ingest SentinelAI's own operational logs (e.g., mentioning an affected service name) as customer evidence.
- **Recommended Correction**: Mandate explicit label/stream isolation (`service_namespace="sentinelai-internal"`) between SentinelAI's internal telemetry and investigated target telemetry in `§5.3` and `§14`.
- **Other Specification Change Required**: No.

### `MAJ-005` — Logging Contract and Health Probe Alignment with `src/logging_config.py` & `SPEC-013 v1.1`

- **Finding ID**: `MAJ-005`
- **Severity**: Major
- **Section & Requirement ID**: `§6.1`, `§11.1–§11.4`, `OBS-AC-002`, `OBS-AC-013`
- **Explanation**: `§6.1` lists `service.name`, `service.version`, `environment`, `event.name`, `trace_id`, `span_id`, `request_id`, `correlation_id`, `incident_id`, `investigation_id`, `error.type`, and `error.message`, whereas current `src/logging_config.py` (`JsonLogFormatter`) emits only `timestamp`, `level`, `logger`, `correlation_id`, `message` (and optional `exception`). Additionally, `§11` references `SPEC-008` health semantics without cross-referencing the canonical `/healthz`, `/readyz`, and `/api/v1/health` endpoints established in `SPEC-013 v1.1 §12.3`.
- **Why it matters**: Clarifies which `§6.1` fields are mandatory in MVP JSON logs and keeps unauthenticated probe paths consistent across `SPEC-008`, `SPEC-013`, and `SPEC-014`.
- **Recommended Correction**: Distinguish mandatory MVP JSON log fields vs. optional contextual fields in `§6.1`, and cross-reference `/healthz`, `/readyz`, and `/api/v1/health` in `§11`.
- **Other Specification Change Required**: No.

### `MAJ-006` — `OBS-AC` Table Lacks `Owner` and `Verification` Columns

- **Finding ID**: `MAJ-006`
- **Severity**: Major
- **Section & Requirement ID**: `§19` (`OBS-AC-001`–`024`), `§22`
- **Explanation**: `§19` (`OBS-AC-001`–`024`) has only `ID` and `Acceptance criterion` columns, lacking `Owner` and `Verification` columns (unlike `SPEC-012 v1.1 §20` and `SPEC-013 v1.1 §24`).
- **Why it matters**: `§22` Traceability requires every requirement to map to a test case and responsible service owner.
- **Recommended Correction**: Add `Owner` and `Verification` columns to `§19` (`OBS-AC-001`–`024`).
- **Other Specification Change Required**: No.

---

## 5. Minor Findings

### `MIN-001` — Specify Concrete Bounded Exporter Queue Defaults

- **Finding ID**: `MIN-001`
- **Severity**: Minor
- **Section & Requirement ID**: `§15.1`, `§15.2`, `OBS-AC-019`
- **Explanation**: `§15.1`–`§15.2` require bounded export retries, queues, and memory growth without specifying default queue/batch/timeout bounds (e.g., `max_queue_size`, `max_export_batch_size`, `export_timeout_ms`).
- **Why it matters**: Concrete defaults make `OBS-AC-019` directly testable.
- **Recommended Correction**: Add configurable MVP defaults for exporter queue size, batch size, and export timeout in `§15.1` / `§16`.
- **Other Specification Change Required**: No.

### `MIN-002` — Align `§18` Repository Structure with Existing Project Layout

- **Finding ID**: `MIN-002`
- **Severity**: Minor
- **Section & Requirement ID**: `§18`
- **Explanation**: `§18` proposes `observability/otel-collector/`, `observability/grafana/`, etc., without referencing `src/logging_config.py`, `src/telemetry/` (or `src/observability/`), or `compose.yaml` integration.
- **Why it matters**: Ensures instrumentation modules and Grafana/OTel provisioning directories fit cleanly into the existing `src/` + root `compose.yaml` layout.
- **Recommended Correction**: Note `src/` instrumentation paths alongside `observability/` provisioning configs in `§18`.
- **Other Specification Change Required**: No.

### `MIN-003` — Cover URL-Embedded Tokens in Log and Span Scrubbing

- **Finding ID**: `MIN-003`
- **Severity**: Minor
- **Section & Requirement ID**: `§6.4`, `§8.4`, `§14`
- **Explanation**: `§6.4` and `§14` prohibit logging credentials and authorization headers, but should also explicitly require scrubbing query-string tokens/secrets in HTTP client span URLs (`http.url` / `url.full`).
- **Why it matters**: OTel HTTP auto-instrumentation attaches full URLs to spans by default, which can leak query parameters if not sanitized.
- **Recommended Correction**: Add URL query-parameter secret redaction to `§8.4` and `§14`.
- **Other Specification Change Required**: No.

---

## 6. Suggestions

### `SUG-001` — Add Instrumentation Overhead Benchmark in Podman

- **Finding ID**: `SUG-001`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§17.4`, `OBS-AC-022`
- **Explanation**: Define a repeatable Podman benchmark comparing mock-model investigation latency and RSS with OTel instrumentation enabled vs. disabled/no-op.
- **Why it matters**: Makes `OBS-AC-022` straightforward to verify in `pytest`.
- **Recommended Correction**: Add a baseline overhead comparison requirement in `§17.4`.
- **Other Specification Change Required**: No.

### `SUG-002` — Default to No-Op OTel Exporter When Collector Is Disabled

- **Finding ID**: `SUG-002`
- **Severity**: Suggestion
- **Section & Requirement ID**: `§5.3`, `§16`
- **Explanation**: Explicitly specify `SENTINEL_OTEL__ENABLED=false` (no-op / in-memory exporter) as the default for Profile A/dev runs without an OTel Collector container.
- **Why it matters**: Prevents noisy connection-refused exporter warnings during local development and unit tests.
- **Recommended Correction**: Document `SENTINEL_OTEL__ENABLED=false` default in `§5.3` / `§16`.
- **Other Specification Change Required**: No.

---

## 7. Cross-Specification Consistency Findings

| Spec | Area | Consistency Status | Notes |
|---|---|---|---|
| `SPEC-005 v1.1` | Service ownership (`ADR-001`) | **Conflict (`CRIT-001`)** | `§5.1`, `§5.2`, `§8.1` still assign observability provider adapters and evidence queries to Go instead of Python. |
| `SPEC-006` | LangGraph stages & lifecycle | Partial (`MAJ-002`) | `§9.1` matches graph stages; `§7.4` omits `waiting_for_review` and `paused`. |
| `SPEC-007` | Evidence, hypothesis, RCA contracts | Consistent | `§6.4`, `§9.5`, `§14` preserve evidence IDs without duplicating raw telemetry payloads. |
| `SPEC-008 v1.1` | API correlation & health | Partial (`MAJ-005`) | Correlation headers (`X-Request-ID`, `X-Correlation-ID`) match; `§11` should cross-reference `/healthz`, `/readyz`, `/api/v1/health`. |
| `SPEC-010 v1.1` | Provider adapters | Conflict/Gap (`CRIT-001`, `MAJ-003`) | Python owns adapters; `§7.6` omits `DeploymentAdapter`. |
| `SPEC-011 v1.1` | Security & audit separation | Consistent (`MIN-003`) | `§6.5` preserves audit vs. operational log separation; add URL query-param redaction on OTel HTTP spans. |
| `SPEC-012 v1.1` | Testing & benchmarks | Partial (`MAJ-006`, `SUG-001`) | `§17` aligns with `SPEC-012`; `§19` needs `Owner` & `Verification` columns. |
| `SPEC-013 v1.1` | Deployment profiles & probes | Partial (`MAJ-004`, `MAJ-005`) | Aligns with `observability`/`full` profiles; needs internal-vs-customer LGTM stream isolation. |

---

## 8. Recommended Corrections in Priority Order

1. **Resolve `CRIT-001`**: Update `§5.1`, `§5.2`, `§8.1`, `§12.2`/`§12.3`, and `§19` to reflect Python AI Engine ownership of observability provider adapters (`SPEC-005 v1.1 ADR-001`).
2. **Define Canonical Metric Contract (`MAJ-001`)**: Add canonical OTel metric names, instrument types, units, and bounded attributes in `§7`, and clarify OTLP vs. `/metrics` scrape support.
3. **Complete Lifecycle & Provider Coverage (`MAJ-002`, `MAJ-003`)**: Add `waiting_for_review` and `paused` to `§7.4`/`§12.4`, and add `deployment` (`DeploymentAdapter`) to `§7.6`.
4. **Enforce Stream Isolation & Contract Alignment (`MAJ-004`, `MAJ-005`)**: Require `service_namespace="sentinelai-internal"` isolation in `§5.3`/`§14`, align `§6.1` MVP log fields with `src/logging_config.py`, and cross-reference `/healthz`, `/readyz`, `/api/v1/health` in `§11`.
5. **Improve Traceability & Hardening (`MAJ-006`, `MIN-001`–`MIN-003`, `SUG-001`–`SUG-002`)**: Add `Owner` and `Verification` columns to `§19`, specify bounded exporter queue defaults (`§15.1`), align `§18` paths, add OTel HTTP URL token scrubbing, and document `SENTINEL_OTEL__ENABLED=false` default.

---

## 9. Confirmation of Review-Only Scope

- **No application code, Grafana dashboards, OTel configurations, or test files were created or modified.**
- **No approved specifications (`specs/spec1.md` through `specs/spec14.md`) were modified.**
- **Only this review artifact (`docs/reviews/SPEC-014-review.md`) was written.**
