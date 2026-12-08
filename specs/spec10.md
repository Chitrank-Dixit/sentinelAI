# SPEC-010: Observability Integration Architecture

**Document ID:** SPEC-010  
**Version:** 1.1  
**Status:** Draft for Review (Revised per SPEC-010-review.md)  
**Parent Specifications:** SPEC-001, SPEC-002, SPEC-004, SPEC-005, SPEC-006, SPEC-007, SPEC-008, SPEC-009  
**Last Updated:** 2026-12-08  
**Target Path:** `specs/spec10.md` (canonical) / `docs/05-integrations/observability-integration-architecture.md`

---

## 1. Purpose

This specification defines how SentinelAI integrates with external observability systems to retrieve logs, metrics, traces, and deployment events for AI-assisted incident investigation.

It establishes:

- Supported observability providers.
- Provider adapter architecture.
- Telemetry retrieval responsibilities.
- Query execution and resource limits.
- Evidence normalization and provenance.
- Service and telemetry identity mapping.
- Partial failure handling.
- Integration security.
- Provider health and diagnostics.
- Integration testing and acceptance criteria.

The objective is to provide the AI investigation engine with reliable, bounded, and traceable telemetry evidence without coupling the investigation workflow to any particular observability vendor.

## 1.1 Architectural Context

SentinelAI consumes existing observability infrastructure. It does not replace it.

The initial integration target is Grafana LGTM:

| Component | Responsibility |
|---|---|
| Grafana | Observability visualization and datasource management |
| Loki | Log storage and LogQL queries |
| Prometheus | Metrics storage and PromQL queries |
| Tempo | Distributed trace storage and retrieval |
| OpenTelemetry Collector | Telemetry collection, processing, and export |

SentinelAI retrieves telemetry from the appropriate backend APIs.

Grafana dashboards remain useful to engineers, but SentinelAI must not require Grafana's frontend or dashboard interface to perform telemetry retrieval.

---

## 2. Goals and Non-Goals

### 2.1 Goals

1. Retrieve logs, metrics, and traces from Grafana LGTM-compatible services.
2. Support OpenTelemetry-based instrumentation and collection.
3. Provide a consistent provider integration architecture.
4. Normalize retrieved telemetry into the evidence contracts defined by SPEC-007.
5. Preserve source metadata and query provenance.
6. Support concurrent evidence retrieval with bounded resource consumption.
7. Handle unavailable providers without terminating unrelated evidence retrieval.
8. Provide predictable timeouts, retries, cancellation, and error classification.
9. Support multiple observability providers in future versions.
10. Keep telemetry provider adapters isolated behind a clean `src/providers/` abstraction boundary, separated from LangGraph investigation nodes (`SPEC-005 ADR-001`).

### 2.2 Non-Goals

The MVP will not:

- Build a log storage engine.
- Build a metrics database.
- Build a distributed tracing backend.
- Replace Grafana.
- Replace Prometheus, Loki, or Tempo.
- Automatically deploy OpenTelemetry instrumentation into arbitrary applications.
- Provide unrestricted user-defined query execution.
- Allow LLMs to execute arbitrary provider queries without validation.
- Automatically remediate production systems.
- Introduce Kafka or another event-streaming platform.
- Require Kubernetes.
- Require Redis or a vector database.

---

## 3. Integration Architecture

### 3.1 High-Level Architecture

Per `SPEC-005 v1.1 ADR-001` and `SPEC-008 v1.1 §9.2`, Go owns `provider_configurations`, `services`, and `deployments` domain metadata, while the **Python AI Engine (`src/providers/`)** owns the read-only Grafana LGTM adapters, bounded query execution, and evidence normalization.

```mermaid
flowchart TD
    A[Next.js Frontend] -->|/api/v1/*| B[Go Control Plane]
    B -->|Internal Config & Context| M[Python AI Engine]
    M --> C[ProviderRegistry & Adapters]

    C --> D[Loki Adapter]
    C --> E[Prometheus Adapter]
    C --> F[Tempo Adapter]
    C --> G[Deployment Event Adapter]

    D --> H[Loki]
    E --> I[Prometheus]
    F --> J[Tempo]
    G --> K[(Deployment Store)]

    L[OpenTelemetry Collector] --> H
    L --> I
    L --> J

    B --> N[(PostgreSQL - sentinel_app)]
    M --> O[(PostgreSQL - sentinel_ai)]
```

The diagram represents logical responsibilities. Deployment and networking details are defined by SPEC-013.

### 3.2 Responsibility Ownership

| Component | Responsibility |
|---|---|
| Go Control Plane | Public API, `provider_configurations`, `services`, `deployments` metadata, credential storage |
| Python AI Engine (`src/providers/`) | Read-only LGTM adapters, query validation, bounded execution, redaction, SPEC-007 normalization |
| LangGraph Workflow | Investigation planning and evidence interpretation (consumes normalized `EvidenceItem`s only) |
| PostgreSQL | Domain metadata (`sentinel_app`), AI evidence & checkpoints (`sentinel_ai`) |
| OpenTelemetry Collector | Telemetry reception, processing, and export |
| Grafana | Visualization and optional dashboard linking |

### 3.3 Strict Service Boundary

The following restrictions are mandatory:

- The frontend must never call observability provider APIs or Python internal endpoints directly.
- Provider credentials must never be exposed to the browser, LLM prompts, logs, or evidence provenance.
- Provider-specific query syntax must not leak into frontend components.
- LangGraph investigation nodes must consume normalized `EvidenceItem`s rather than provider-specific raw response structures.
- Go must not implement LangGraph or AI investigation orchestration.

These restrictions preserve the architecture defined by SPEC-005 v1.1 (`ADR-001`).

---

## 4. Supported Integrations

### 4.1 MVP Provider Matrix

| Integration | MVP support | Purpose |
|---|---|---|
| Loki | Required | Log retrieval |
| Prometheus | Required | Metrics retrieval |
| Tempo | Required | Trace retrieval |
| OpenTelemetry Collector | Required integration path | Telemetry ingestion and export |
| Grafana | Optional supporting integration | Datasource discovery and dashboard links |
| Deployment event source | Basic implementation required | Deployment correlation |

### 4.2 Loki Integration

Loki provides centralized log retrieval.

The Go Loki adapter must support:

- Connectivity validation.
- LogQL query execution.
- Time-range queries.
- Service-scoped queries.
- Label-based filtering.
- Bounded log result retrieval.
- Pagination or continuation where supported.
- Provider error classification.
- Query timeout and cancellation.

The adapter must use Loki's `/loki/api/v1/query_range` (with nanosecond epoch timestamps, `direction=backward`, and bounded `limit`) rather than depending on Grafana dashboard rendering.

The adapter must preserve:

- Log timestamp.
- Log content.
- Relevant labels.
- Stream or source metadata.
- Query time range.
- Provider identity.
- Query provenance.

#### Log Query Constraints

Log retrieval must enforce:

- Maximum time range.
- Maximum returned entries.
- Maximum response size.
- Maximum query execution duration.
- Maximum concurrency.
- Allowed query complexity.

The system must not allow an investigation to retrieve unlimited logs.

Log content must be treated as untrusted input.

### 4.3 Prometheus Integration

Prometheus provides metrics retrieval.

The Go Prometheus adapter must support:

- Connectivity validation.
- PromQL instant queries.
- PromQL range queries.
- Service-scoped metric retrieval.
- Time-range selection.
- Query step configuration.
- Bounded response sizes.
- Query timeout and cancellation.

The Prometheus adapter must target `/api/v1/query` (instant) and `/api/v1/query_range` (range), automatically clamping `step = max((end - start) / 250, min_step)` (where `min_step >= 15s`) so wide windows do not exceed Prometheus's 11,000-sample-per-series limit, and rejecting unbounded regex matchers.

The adapter should preserve:

- Metric name.
- Labels.
- Sample timestamps.
- Sample values.
- Query range.
- Query step.
- Provider identity.
- Query provenance.

#### Metrics Query Constraints

The adapter must enforce:

- Maximum time range.
- Maximum sample count.
- Minimum permitted query step.
- Maximum response size.
- Maximum query duration.
- Maximum concurrent requests.

Queries that could produce unbounded or excessively expensive results must be rejected or constrained.

PromQL must not be treated as harmless simply because it is read-only. Expensive queries can still degrade the observability backend.

### 4.4 Tempo Integration

Tempo provides distributed trace retrieval.

The Go Tempo adapter must support:

- Connectivity validation.
- Trace lookup by trace identifier.
- Trace search using supported query capabilities.
- Time-range constrained searches.
- Service and operation filtering where supported.
- Bounded result retrieval.
- Trace detail retrieval.
- Provider error classification.
- Timeout and cancellation.

The adapter must preserve, where available:

- Trace identifier.
- Span identifier.
- Parent span identifier.
- Service name.
- Operation name.
- Span start and end timestamps.
- Duration.
- Status.
- Relevant attributes.
- Provider identity.
- Query provenance.

The Tempo adapter must target `/api/search` (bounded search) and `/api/traces/{traceID}` (truncating spans and attributes to configured caps before normalization to avoid multi-megabyte OTLP payloads) and account for trace sampling.

**Absence of a trace is not proof that an operation did not occur.** The result may be affected by sampling, retention, ingestion delays, or search limitations.

### 4.5 Grafana Integration

Grafana is primarily a visualization and datasource management platform.

The initial integration may support:

- Grafana connectivity validation.
- Datasource discovery, when authorized and supported.
- Dashboard URL generation or linking, where appropriate.
- Basic provider metadata.

Grafana must not be a mandatory dependency for direct Loki, Prometheus, and Tempo queries.

If Grafana is unavailable but the configured telemetry backends are accessible, SentinelAI should continue retrieving telemetry.

Dashboard links must be treated as convenience references, not evidence themselves.

### 4.6 OpenTelemetry Integration

OpenTelemetry provides vendor-neutral instrumentation and telemetry collection.

The initial architecture assumes that applications or infrastructure send telemetry through an OpenTelemetry Collector, which exports data into the configured observability backends.

The Collector may support:

- OTLP/gRPC ingestion.
- OTLP/HTTP ingestion.
- Resource attribute processing.
- Attribute enrichment.
- Batching.
- Filtering.
- Export to supported backends.

SentinelAI does not initially need to operate as a replacement OpenTelemetry Collector.

The integration architecture must document which component receives telemetry and which component stores or serves it.

Important distinction:

**The OpenTelemetry Collector is not the query database.** SentinelAI retrieves historical evidence from the configured telemetry backends, not from an assumption that the Collector permanently stores all received telemetry.

#### OpenTelemetry Semantic Conventions

The architecture should encourage consistent use of OpenTelemetry resource attributes and semantic conventions.

Relevant attributes may include:

- `service.name`
- `service.namespace`
- `service.version`
- `deployment.environment.name`
- `deployment.id`
- `host.name`
- `k8s.namespace.name`
- `k8s.pod.name`

These are examples, not a requirement that every application provides every attribute.

The system must handle missing or differently named attributes through explicit mapping configuration.

---

## 5. Provider Adapter Architecture

### 5.1 Design Principle

Provider-specific logic must remain behind a common integration boundary.

The investigation workflow must not need to know whether evidence came from Loki, another log provider, or a future observability platform.

### 5.2 Provider Adapter Package Structure (`src/providers/`)

```text
src/
└── providers/
    ├── base.py          # Common ObservabilityProvider protocol & SSRF/limit guards
    ├── registry.py      # ProviderRegistry, config resolution, connectivity checks
    ├── loki.py          # Loki HTTP adapter (/loki/api/v1/query_range) + redaction
    ├── prometheus.py    # Prometheus HTTP adapter (/api/v1/query_range) + step clamping
    ├── tempo.py         # Tempo HTTP adapter (/api/search, /api/traces/{id}) + span cap
    └── deployments.py   # Deployment event adapter (records & queries deployment events)
```

This is a suggested structure. The implementation may use a simpler organization if it preserves the same boundaries.

### 5.3 Adapter Responsibilities

Each provider adapter must:

1. Accept a validated query request.
2. Resolve the correct provider configuration.
3. Authenticate using backend-held credentials.
4. Execute a bounded provider request.
5. Handle provider-specific errors.
6. Convert the response into the normalized evidence representation.
7. Preserve relevant source metadata.
8. Return a consistent result or typed error.
9. Respect request cancellation.
10. Record appropriate operational telemetry.

### 5.4 Common Gateway Responsibilities

The gateway must:

- Select the appropriate provider adapter.
- Validate request scope.
- Apply global and provider-specific limits.
- Enforce timeouts.
- Coordinate concurrent retrieval.
- Aggregate partial results.
- Propagate cancellation.
- Preserve correlation identifiers.
- Return consistent error semantics.

### 5.5 Provider Capabilities

Providers must expose their supported capabilities.

Examples:

| Capability | Loki | Prometheus | Tempo |
|---|---|---|---|
| Time-range query | Yes | Yes | Yes |
| Service filtering | Label-dependent | Label-dependent | Attribute-dependent |
| Exact identifier lookup | Provider-specific | Not generally applicable | Trace ID |
| Pagination | API-dependent | API-dependent | API-dependent |
| Range aggregation | Log query dependent | Yes | Search dependent |

The implementation must not assume that every provider supports identical filtering, pagination, or query capabilities.

Capability discovery should be explicit rather than inferred from provider names.

---

## 6. Service and Telemetry Identity Mapping

### 6.1 Problem

A registered service in SentinelAI may use a different identifier from the service represented in telemetry.

For example:

| SentinelAI service | Telemetry attribute |
|---|---|
| Checkout API | `service.name=checkout-service` |
| Payment API | `service.name=payment-service` |
| Inventory API | `service.name=inventory-service` |

The mapping must be explicit and maintainable.

### 6.2 Requirements

The integration layer must support:

- Mapping SentinelAI service identifiers to telemetry service names.
- Mapping service identifiers to provider-specific labels.
- Optional environment mappings.
- Namespace or cluster context where supported.
- Multiple telemetry identifiers for one service.
- Validation of mappings against available provider capabilities.

### 6.3 Mapping Rules

- Do not assume display names equal telemetry identifiers.
- Do not silently substitute one service mapping for another.
- Missing mappings must be reported explicitly.
- Mapping changes must not rewrite historical evidence.
- Mapping configuration must follow the domain ownership defined by SPEC-004 and SPEC-005.

### 6.4 Environment Isolation

Where multiple environments exist, telemetry queries must preserve environment scope.

For example:

- Development.
- Staging.
- Production.

An investigation for one environment must not silently retrieve evidence from another.

If the environment cannot be established reliably, the system must report the ambiguity rather than invent a default.

---

## 7. Evidence Retrieval and Query Architecture

### 7.1 Investigation Context

A telemetry query should be constrained using relevant incident and service context.

Potential inputs include:

- Incident identifier.
- Investigation identifier.
- Affected service.
- Environment.
- Incident start and end time.
- Configured investigation time window.
- Related services.
- Deployment context.
- Previous investigation findings.

The authoritative request and response fields must follow SPEC-008.

### 7.2 Time Window Strategy

The system should use incident-relative time windows.

A query may include:

- A period before the incident.
- The incident period.
- A period after the incident, where useful.

The exact default window and maximum permitted duration must be configurable and documented.

The system must:

- Validate start and end timestamps.
- Reject invalid or reversed ranges.
- Apply configured maximum duration.
- Normalize timestamps consistently.
- Preserve timezone information.
- Avoid silently changing requested time ranges.

The AI planner may request a narrower or broader time range within the configured limits.

### 7.3 Query Planning

The AI investigation planner may request evidence through the tools exposed by the Python AI Engine.

However, actual provider query execution remains controlled by Go.

The architecture should separate:

1. Investigation intent.
2. Query request construction.
3. Query validation.
4. Provider-specific query translation.
5. Execution.
6. Response normalization.

The LLM must not have unrestricted control over provider APIs.

### 7.4 Query Validation

Before execution, Go must validate:

- Provider availability.
- Service and environment scope.
- Time range.
- Query structure.
- Supported query capabilities.
- Result limits.
- Query complexity.
- Request size.
- Authorization and provider configuration.

Reject invalid or unsupported requests with a meaningful typed error.

### 7.5 Query Templates and Constraints

The implementation should prefer controlled query construction.

Examples:

- Service-specific log retrieval.
- Error log retrieval.
- Latency-related metric retrieval.
- Request rate retrieval.
- Error-rate retrieval.
- Trace retrieval for relevant service operations.

The AI Engine may suggest query intent, but Go must enforce the permitted query structure and resource limits.

Arbitrary unrestricted query execution is outside the MVP.

---

## 8. Concurrent Evidence Retrieval

### 8.1 Parallel Retrieval

The investigation workflow may retrieve logs, metrics, traces, and deployment information concurrently.

Go must support bounded concurrent retrieval.

For example:

```mermaid
flowchart TD
    A[Evidence Request] --> B[Query Validation]
    B --> C[Bounded Task Scheduler]
    C --> D[Loki Query]
    C --> E[Prometheus Query]
    C --> F[Tempo Query]
    C --> G[Deployment Query]
    D --> H[Result Aggregator]
    E --> H
    F --> H
    G --> H
    H --> I[Normalized Evidence Response]
```

### 8.2 Concurrency Controls

The system must support:

- Maximum concurrent provider requests.
- Per-provider concurrency limits.
- Per-investigation request limits.
- Per-query timeouts.
- Overall retrieval deadlines.
- Request cancellation.
- Bounded response sizes.

Limits must be configurable.

The implementation must not create unbounded goroutines or allow one investigation to exhaust all available provider connections.

### 8.3 Partial Results

A failure in one provider must not automatically discard successful results from other providers.

Example:

| Provider | Result |
|---|---|
| Loki | Success |
| Prometheus | Success |
| Tempo | Timeout |
| Deployment source | No matching events |

The response must preserve successful results and clearly report the Tempo failure.

Partial results must follow SPEC-007 and SPEC-008.

### 8.4 Cancellation

When an investigation is cancelled:

- Go must cancel active provider requests where possible.
- Pending requests must not start after cancellation.
- Provider calls must respect context cancellation.
- Partial results may be retained according to evidence persistence rules.
- Cancellation must not be confused with provider failure.

A browser disconnect alone must not cancel provider requests or the investigation.

---

## 9. Evidence Normalization and Provenance

### 9.1 Normalization Objective

Different providers represent similar information differently.

SentinelAI must convert provider responses into the evidence contracts defined by SPEC-007.

Normalization belongs to the `src/providers/` adapter boundary (`SPEC-005 ADR-001`).

### 9.2 Normalization Responsibilities

The integration layer must preserve, where available:

- Evidence type.
- Source provider.
- Source identifier.
- Service association.
- Observation timestamp (or `timestamp_available: false`).
- Collection timestamp.
- Relevant time range.
- Normalized content (`snippet <= 2000` chars) with deterministic secret/token redaction applied (`redacted: true` per `SPEC-007 v1.1`).
- Relevant source metadata (`attributes` bounded per `SPEC-007`).
- Query provenance.
- Collection limitations.

Exact field names and serialization must follow SPEC-007.

### 9.3 Provider Metadata Preservation

Normalization must not destroy information required for later investigation.

Where appropriate, preserve provider-specific metadata in a bounded, structured metadata field.

Do not force provider-specific data into unrelated normalized fields.

### 9.4 Provenance

Every collected evidence item must be traceable to its origin.

Provenance should identify:

- Provider.
- Provider instance or configured source.
- Query type.
- Query time range.
- Relevant service scope.
- Collection timestamp.
- Query execution outcome.
- Any transformations or truncation.

Sensitive credentials must never appear in provenance.

### 9.5 Evidence Integrity

The system must distinguish:

- Original provider content.
- Normalized representation.
- AI-generated summary.
- AI-generated interpretation.

AI-generated summaries must not replace the underlying source evidence.

Where evidence is truncated or transformed, that limitation must be visible.

### 9.6 Duplicate Evidence

Multiple queries may retrieve overlapping evidence.

The integration and evidence aggregation layers should support duplicate detection or reference deduplication.

Deduplication must not remove distinct observations merely because their text is similar.

The authoritative evidence identity and relationship rules remain defined by SPEC-007.

---

## 10. Deployment Event Integration

### 10.1 Problem

Deployment events are important for incident investigation, but they are not automatically guaranteed by Loki, Prometheus, or Tempo.

SentinelAI must define a separate deployment event source.

### 10.2 MVP Approach

The MVP must support a deployment event registry and ingestion API (`POST /api/v1/deployments` and `GET /api/v1/deployments`) backed by `DeploymentStore` / `DeploymentAdapter` (`SPEC-004 §4.4`, `SPEC-007`).

It records and queries:

- Service identifier.
- Deployment identifier.
- Deployment timestamp.
- Version or release identifier.
- Environment.
- Deployment source.
- Relevant metadata.

The data model must align with SPEC-004 and SPEC-007.

### 10.3 Future Integrations

Future deployment event sources may include:

- GitHub Actions.
- GitLab CI/CD.
- Argo CD.
- Kubernetes deployment events.
- Other deployment platforms.

These are future integrations and must not be represented as available MVP capabilities unless implemented and tested.

### 10.4 Deployment Evidence Semantics

The system must distinguish:

- Deployment event found.
- No matching deployment event found.
- Deployment source unavailable.
- Deployment history incomplete.
- Deployment source not configured.

The absence of a recorded deployment must not be presented as proof that no deployment occurred.

---

## 11. Failure Handling

### 11.1 Error Categories

The integration layer should classify failures into categories such as:

| Error category | Meaning |
|---|---|
| Configuration error | Invalid provider configuration |
| Authentication error | Credentials rejected |
| Authorization error | Provider access denied |
| Connection error | Provider unreachable |
| Timeout | Query exceeded allowed duration |
| Rate limited | Provider rejected requests due to limits |
| Query validation error | Query is invalid or unsupported |
| Response error | Provider returned malformed or unexpected data |
| Resource limit exceeded | Request exceeds configured limits |
| Cancelled | Request was cancelled |
| Internal error | Unexpected integration failure |

The implementation must use typed errors or an equivalent structured classification.

### 11.2 Retry Strategy

Retries must be bounded (default max `2` retries with exponential backoff `0.5s, 1.0s`, honoring `Retry-After` up to `5s` when rate-limited, and never exceeding the per-task deadline).

Appropriate retry candidates include `502`, `503`, `504`, `429`, and transient network timeouts/connect errors.

Do not automatically retry `400`, `401`, `403`, `404`, unsupported capabilities, or explicitly cancelled requests.

Retries must respect the overall investigation deadline.

### 11.3 Circuit Breaking and Provider Isolation

The integration architecture should prevent a persistently failing provider from degrading unrelated requests.

Provider isolation may use:

- Bounded connection pools.
- Concurrency limits.
- Failure tracking.
- Circuit-breaking behavior.
- Recovery probes.

The exact circuit-breaker implementation may be selected during engineering design.

It must not introduce a new external infrastructure dependency without an ADR.

### 11.4 Provider Failure Semantics

A provider failure must be represented as a retrieval failure, not as an empty evidence result.

Examples:

| Situation | Correct interpretation |
|---|---|
| Query succeeds with zero records | No matching records returned |
| Provider timeout | Evidence retrieval failed |
| Provider unavailable | Source unavailable |
| Invalid query | Query rejected |
| Provider returns partial data | Partial retrieval |
| Investigation cancellation | Request cancelled |

These distinctions are mandatory for reliable RCA.

---

## 12. Provider Configuration and Connection Management

### 12.1 Configuration Requirements

Each provider configuration should support, as applicable:

- Provider type.
- Display name.
- Endpoint URL.
- Authentication method.
- TLS settings.
- Configured capabilities.
- Environment or scope restrictions.
- Query limits.
- Connection timeout.
- Request timeout.
- Enabled/disabled state.

The exact persistence schema must follow SPEC-004.

### 12.2 Credentials

Credentials must:

- Be stored only in the backend security boundary.
- Never be embedded in frontend bundles.
- Never be returned in plaintext through public APIs.
- Be masked in configuration responses.
- Be redacted from logs and error messages.
- Support secure replacement and rotation.

Secret encryption, storage, and authorization details are governed by SPEC-011.

### 12.3 Connectivity Validation

A connectivity check should validate:

1. Endpoint reachability.
2. Authentication.
3. Authorization for the required read operation.
4. Basic provider API compatibility.

A successful network connection alone does not establish that a provider is usable.

### 12.4 Configuration Changes

Configuration changes must:

- Be validated before activation.
- Avoid disrupting in-flight requests unnecessarily.
- Preserve clear configuration versions or update timestamps.
- Report failed validation.
- Avoid exposing credentials.

The exact configuration API operations must be defined consistently with SPEC-008.

---

## 13. Provider Health and Diagnostics

### 13.1 Health Information

SentinelAI exposes provider configuration and connectivity status aligned with `SPEC-008 v1.1` (`ObservabilityProviderView` and `ProviderConnectivityResult`), including:

- Provider type (`loki`, `prometheus`, `tempo`).
- Enabled or disabled state.
- Base URL and masked credential indicator (`has_auth_token`).
- `max_results_per_query`.
- Connectivity check outcome (`target`, `healthy`, `message`).

Do not expose credentials or sensitive endpoint details unnecessarily.

### 13.2 Health Versus Evidence Availability

Provider health and evidence availability are different concepts.

For example:

- A healthy Loki provider can return zero matching logs.
- A provider can be healthy but have incomplete retention.
- A provider can be unavailable while cached or previously collected evidence remains accessible.

The UI and investigation engine must not confuse these conditions.

### 13.3 Operational Metrics

The Go integration layer should measure:

- Query count.
- Query latency.
- Query failures.
- Timeout count.
- Retry count.
- Rate-limit responses.
- Returned evidence count.
- Response sizes.
- Active provider requests.
- Provider health transitions.

Detailed application observability requirements are defined in SPEC-014.

---

## 14. Resource Management and Performance

### 14.1 Resource Limits

The integration layer must enforce configurable limits aligned with `SPEC-006 v1.1 §13.3`:

- Per-query execution timeout: default `10s` (range `0.1s–120s`).
- Maximum query time range: default `24h` (`86400s`).
- Maximum returned records per query: default `50` (max `500`), capped at `100` `EvidenceItem`s per investigation.
- Maximum response body size: default `5 MiB` (`5_242_880` bytes).
- Minimum Prometheus query step: `15s` (auto-clamped for wide ranges).
- Maximum concurrent provider requests: default `4` per investigation.
- Maximum retries: `2` within task deadline.
- Maximum evidence snippet length: `2000` characters (`SPEC-007`).

### 14.2 Memory Management

Large provider responses must not be loaded or retained without bounds.

Requirements:

- Avoid unnecessarily buffering unlimited responses.
- Bound log and trace payloads.
- Avoid passing large raw telemetry collections into the AI Engine.
- Store large raw payloads separately where required by the data architecture.
- Pass references and bounded representations to LangGraph state.

The evidence persistence model must follow SPEC-007.

### 14.3 Caching

Caching is not a mandatory MVP capability.

If caching is introduced later, it must:

- Respect time ranges.
- Respect provider and service scope.
- Have bounded storage and expiration.
- Avoid returning stale data without indicating its age.
- Avoid confusing cached results with newly collected evidence.
- Respect investigation and evidence provenance requirements.

Caching must not be used to hide provider failures.

### 14.4 Scalability

The MVP should use a simple, bounded integration gateway.

Future scaling may include:

- Independent provider worker pools.
- Distributed query execution.
- Queue-based evidence collection.
- Provider-specific rate controls.

These changes require measured justification and an ADR.

---

## 15. Security Requirements

### 15.1 Network Security

Provider endpoints must be validated.

The backend must prevent requests to unintended internal or external destinations.

Requirements include:

- Restrict provider endpoint configuration to `http://` and `https://` URL schemes only.
- Validate hostname and endpoint configuration.
- Block link-local cloud metadata endpoints (`169.254.169.254`, `169.254.0.0/16`, `fd00:ec2::254`) while permitting explicit self-hosted Podman Compose / private network service endpoints (`loki`, `prometheus`, `tempo`, `host.containers.internal`).
- Apply TLS validation where applicable.
- Disable automatic HTTP redirects (`follow_redirects = false`) to prevent redirect-based SSRF.
- Enforce request timeouts.

The security specification, SPEC-011, defines additional enterprise security controls.

### 15.2 Authentication and Authorization

- Use provider-supported authentication methods.
- Do not embed provider credentials in query strings.
- Never expose credentials to LLM prompts, logs, evidence provenance, or the browser.
- Restrict provider configuration operations to authorized backend operations.
- Use read-only credentials wherever possible.

### 15.3 Read-Only Guarantee

The MVP observability integration must be read-only.

It may:

- Read logs.
- Read metrics.
- Read traces.
- Read provider metadata.
- Validate connectivity.

It must not:

- Delete telemetry.
- Modify dashboards.
- Change alerting configuration.
- Change provider retention.
- Modify production infrastructure.
- Execute remediation.

### 15.4 Untrusted Telemetry

Telemetry is untrusted input.

Logs, span attributes, labels, and metadata may contain:

- Arbitrary text.
- Malformed content.
- Sensitive values.
- Prompt-injection attempts.
- Unexpected payload sizes.

Requirements:

- Treat telemetry as data, never instructions.
- Never execute commands extracted from telemetry.
- Do not allow telemetry to modify investigation tool permissions.
- Apply appropriate output and size limits.
- Redact sensitive content where required.
- Preserve safe provenance.

AI-specific prompt-injection controls are also defined in SPEC-006.

---

## 16. Integration Testing Strategy

### 16.1 Unit Tests

Test:

- Provider adapters.
- Query validation.
- Provider capability checks.
- Response normalization.
- Error classification.
- Timeout handling.
- Cancellation.
- Result-size enforcement.
- Provenance generation.

### 16.2 Contract Tests

Validate:

- Provider request construction.
- Provider response mapping.
- Internal evidence API compatibility.
- SPEC-007 evidence contract compliance.
- Partial-result semantics.
- Error response consistency.

### 16.3 Integration Tests

Use controlled provider instances or test fixtures to validate:

- Loki log retrieval.
- Prometheus instant queries.
- Prometheus range queries.
- Tempo trace lookup.
- Tempo trace search.
- Provider authentication.
- Provider timeout.
- Provider unavailable.
- Invalid query.
- Partial response.
- Rate limiting.
- Service identity mapping.

### 16.4 Synthetic Incident Tests

The synthetic incident platform defined by the project must provide telemetry suitable for validating integrations.

At minimum, test:

1. Elevated application error rate.
2. Database latency.
3. Dependency failure.
4. Failed deployment.
5. Connection-pool exhaustion.

Verify that the expected telemetry can be retrieved and mapped into normalized evidence.

### 16.5 Failure Injection

Test the following:

- Loki unavailable while Prometheus remains available.
- Prometheus timeout while Loki and Tempo remain available.
- Tempo returns no matching traces.
- Invalid provider credentials.
- Provider rate limiting.
- Malformed provider response.
- Missing service mapping.
- Query exceeding configured limits.
- Cancellation during active retrieval.

### 16.6 Test Environment

Integration tests must be runnable in the local Podman environment.

They must not require access to production observability infrastructure.

External credentials must not be required for normal automated testing.

---

## 17. MVP Implementation Phases

### Phase 1: Integration Foundation

- Define common gateway interface.
- Define provider configuration model.
- Define common error model.
- Implement bounded query execution.
- Implement service and environment mapping.
- Implement test fixtures.

### Phase 2: Core Telemetry Providers

- Implement Loki adapter.
- Implement Prometheus adapter.
- Implement Tempo adapter.
- Validate normalized evidence output.
- Add provider connectivity checks.

### Phase 3: Evidence Gateway

- Expose evidence retrieval through Go internal APIs.
- Implement partial-result aggregation.
- Implement cancellation and timeout propagation.
- Integrate with Python investigation tools.

### Phase 4: Deployment Events

- Implement basic deployment event registry.
- Support service and environment association.
- Provide deployment evidence retrieval.

### Phase 5: End-to-End Validation

- Connect the synthetic incident platform.
- Validate evidence collection for each scenario.
- Test partial provider failures.
- Measure query latency and resource consumption.
- Verify evidence provenance.

---

## 18. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| OBS-AC-001 | Provider adapters are isolated behind `src/providers/` (`SPEC-005 ADR-001`) while Go owns configuration/domain metadata | Architecture review |
| OBS-AC-002 | LangGraph nodes consume normalized `EvidenceItem`s via `ProviderRegistry` rather than raw provider responses | Architecture review |
| OBS-AC-003 | Frontend has no direct observability provider access | Security review |
| OBS-AC-004 | Loki adapter supports bounded log retrieval | Integration test |
| OBS-AC-005 | Prometheus adapter supports instant queries | Integration test |
| OBS-AC-006 | Prometheus adapter supports range queries | Integration test |
| OBS-AC-007 | Tempo adapter supports trace retrieval | Integration test |
| OBS-AC-008 | Provider responses map to SPEC-007 evidence contracts | Contract test |
| OBS-AC-009 | Evidence preserves provider provenance | Contract test |
| OBS-AC-010 | Service identity mapping is supported | Integration test |
| OBS-AC-011 | Environment scope is preserved | Integration test |
| OBS-AC-012 | Invalid query ranges are rejected | Unit test |
| OBS-AC-013 | Query execution has configurable timeouts | Integration test |
| OBS-AC-014 | Query response sizes are bounded | Integration test |
| OBS-AC-015 | Provider concurrency is bounded | Load test |
| OBS-AC-016 | Active provider requests support cancellation | Integration test |
| OBS-AC-017 | Partial provider failure does not discard successful results | Integration test |
| OBS-AC-018 | Empty query results differ from provider failures | Contract test |
| OBS-AC-019 | Provider authentication failures are classified correctly | Integration test |
| OBS-AC-020 | Provider rate limiting is handled safely | Integration test |
| OBS-AC-021 | Retries are bounded and respect deadlines | Unit and integration tests |
| OBS-AC-022 | Grafana unavailability does not prevent direct backend queries | Integration test |
| OBS-AC-023 | Deployment events have a separate source and retrieval path | Integration test |
| OBS-AC-024 | Telemetry content is treated as untrusted data | Security test |
| OBS-AC-025 | Provider credentials are never exposed to the frontend, LLM prompts, logs, or provenance | Security test |
| OBS-AC-026 | Provider integration is read-only | Security review |
| OBS-AC-027 | Integration tests run in the local Podman environment | Environment test |
| OBS-AC-028 | Synthetic incident scenarios produce retrievable evidence | E2E test |
| OBS-AC-029 | Large telemetry responses (`> 5 MiB`) and wide PromQL ranges are bounded without OOM | Load / unit test |
| OBS-AC-030 | Provider health is distinguishable from evidence availability | Integration test |
| OBS-AC-031 | SSRF guards reject non-HTTP schemes, cloud metadata IPs (`169.254.169.254`), and disable redirects | Security test |
| OBS-AC-032 | Normalized `EvidenceItem`s redact sensitive tokens and set `redacted = true` | Unit test |

---

## 19. Open Decisions

| ID | Decision | Recommended direction |
|---|---|---|
| OBS-OD-001 | Grafana datasource discovery | Optional; direct backend endpoints remain primary |
| OBS-OD-002 | Initial Loki API compatibility | Target the supported Loki HTTP API version used by the local deployment |
| OBS-OD-003 | Prometheus-compatible backend support | Design adapter for Prometheus-compatible APIs without assuming every extension is available |
| OBS-OD-004 | Tempo query capabilities | Implement only capabilities verified against the selected Tempo version |
| OBS-OD-005 | Default investigation time window | Define configurable defaults and maximum duration |
| OBS-OD-006 | Query limits | Establish conservative initial limits through local benchmarking |
| OBS-OD-007 | Provider credential storage | Resolve in SPEC-011 |
| OBS-OD-008 | Provider configuration API | Reconcile missing or incomplete endpoints with SPEC-008 |
| OBS-OD-009 | Deployment event ingestion mechanism | Start with a Go-owned registry; future CI/CD adapters |
| OBS-OD-010 | Evidence raw-payload retention | Follow SPEC-007 and deployment/storage decisions |
| OBS-OD-011 | Provider health check frequency | Use configurable, bounded checks |
| OBS-OD-012 | Query caching | Defer unless measurement demonstrates a clear benefit |
| OBS-OD-013 | Provider-specific rate limits | Configure independently per provider |
| OBS-OD-014 | OTel Collector deployment | Define default local configuration in SPEC-013 |

Open decisions must be resolved before implementing the affected functionality. They must not be silently converted into assumptions.

---

## 20. Cross-Specification Dependencies and Required Reconciliation

Before implementation, verify the following:

### 20.1 SPEC-004: Domain Model

Confirm that the data model supports:

- Provider configurations.
- Service-to-telemetry mappings.
- Environment association.
- Deployment events.
- Evidence provenance.

### 20.2 SPEC-005: System Architecture

Confirm that:

- Go owns provider integrations.
- Python uses internal evidence APIs.
- Provider credentials remain within the Go security boundary.
- PostgreSQL ownership remains unchanged.

### 20.3 SPEC-006: Investigation Workflow

Confirm that:

- Investigator tools call the Go evidence gateway.
- Query limits align with investigation execution budgets.
- Cancellation propagates to provider requests.
- Partial evidence is handled correctly.
- Provider failure is not interpreted as absence of evidence.

### 20.4 SPEC-007: Evidence Contracts

Confirm that normalized provider responses preserve all required evidence fields and provenance.

Any missing contract fields must be resolved through an explicit SPEC-007 change.

### 20.5 SPEC-008: API and Event Contracts

Verify that the internal evidence endpoints cover all required query operations.

Also verify whether provider configuration and connectivity-check operations have appropriate public and internal API definitions.

If they are missing, propose an explicit API contract update rather than implementing undocumented endpoints.

### 20.6 SPEC-009: UI/UX and Frontend Architecture

Confirm that provider configuration, masked secret indicators (`has_auth_token`), connectivity tests, and partial-failure vs empty-result semantics align with `SPEC-009 v1.1 §6.11` and `§9.1`.

### 20.7 SPEC-011: Security

Resolve:

- Credential encryption and storage.
- Provider authentication.
- Endpoint validation.
- SSRF prevention.
- TLS policy.
- Authorization boundaries.
- Secret rotation.

### 20.7 SPEC-013: Deployment

Define:

- Local LGTM service configuration.
- OpenTelemetry Collector configuration.
- Container networking.
- Persistent volumes.
- Health checks.
- Resource requirements.
- Startup dependencies.

---

## 21. Requirement Traceability

Each requirement must map to:

- Source requirement in SPEC-002 or another parent specification.
- Provider adapter or gateway component.
- Relevant API or data contract.
- Implementation task.
- Verification method.
- MVP milestone.

Provider-specific behavior must remain isolated from AI investigation logic.

---

## 22. Change Management

Changes affecting provider selection, query behavior, evidence normalization, service mapping, security, or integration boundaries must be reviewed against the dependent specifications.

Do not silently introduce new observability platforms, query engines, or infrastructure dependencies.

Material architecture changes require an ADR.

---

## 23. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-08 | Initial observability integration architecture specification |
| 1.1 | 2026-12-08 | Resolved SPEC-010-review.md findings: aligned LGTM adapter ownership with `SPEC-005 ADR-001` & `SPEC-008 v1.1` (`src/providers/`), added deployment event API/adapter contracts (`POST/GET /api/v1/deployments`), specified concrete numeric limits (`10s` timeout, `5 MiB` body, `15s` min PromQL step + auto-clamping, Tempo span truncation, `4` concurrent requests, `2` retries), specified SSRF/redirect/metadata-IP rules (`OBS-AC-031`), mandated normalization redaction (`OBS-AC-032`), aligned `ObservabilityProviderView` diagnostics, and added `SPEC-009` dependency |

**End of SPEC-010**