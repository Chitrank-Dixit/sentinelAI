# SPEC-012: Testing Strategy and AI Evaluation Framework

| Field | Value |
|---|---|
| Document ID | SPEC-012 |
| Title | Testing Strategy and AI Evaluation Framework |
| Version | 1.1 |
| Status | Approved for Implementation |
| Created | 2026-12-09 |
| Parent Specifications | SPEC-001 through SPEC-011 |
| Target Path | `docs/07-testing/testing-strategy-and-ai-evaluation.md` |

---

## 1. Purpose

This specification defines how SentinelAI will be tested, evaluated, and validated throughout development and release.

SentinelAI combines conventional software systems with probabilistic AI workflows. Its quality cannot be established through ordinary unit and integration tests alone.

The testing strategy must verify:

1. Correctness of application behavior.
2. Reliability of service communication and persistence.
3. Correctness of observability integrations and evidence normalization.
4. Durability and recoverability of LangGraph investigations.
5. Security and isolation boundaries.
6. Accuracy and evidential quality of AI-generated investigations.
7. Performance and resource consumption under defined workloads.
8. Reproducibility of evaluation results across model and prompt changes.

This document establishes the test architecture, evaluation methodology, datasets, metrics, release gates, and acceptance criteria.

## 2. Scope

### 2.1 In scope

- Go backend testing.
- Python AI Engine and LangGraph testing.
- Next.js frontend testing.
- API and event contract testing.
- PostgreSQL schema and migration testing.
- Observability adapter testing.
- End-to-end testing.
- Synthetic incident generation and validation.
- AI investigation quality evaluation.
- Security testing.
- Performance and resource testing.
- CI quality gates.
- Test data management and reproducibility.
- Regression testing.

### 2.2 Out of scope

- Production monitoring implementation details.
- Production incident response procedures.
- Full-scale chaos engineering infrastructure for MVP.
- Formal mathematical verification of AI models.
- Guaranteed correctness of probabilistic model outputs.
- Benchmarking every commercially available LLM.
- Automated production remediation testing.

## 3. Testing Principles

### TEST-PR-001: Test requirements, not implementation assumptions

Every test must validate an explicit requirement, contract, business rule, or documented quality attribute.

### TEST-PR-002: Test at multiple levels

Use unit, component, integration, contract, end-to-end, and evaluation tests. Do not rely on one test category.

### TEST-PR-003: Separate deterministic and probabilistic tests

Conventional application behavior should be tested deterministically. AI quality should be measured using repeatable evaluation datasets, explicit scoring criteria, and controlled execution settings.

### TEST-PR-004: Evidence is the basis of AI evaluation

An investigation must not receive a high quality score merely because its final explanation sounds plausible. Conclusions must be supported by the correct evidence.

### TEST-PR-005: Test failure paths

Provider outages, malformed telemetry, partial results, invalid model output, cancellation, retries, and interrupted workflows must be tested deliberately.

### TEST-PR-006: Reproducibility

Evaluation runs must record the model, provider, model parameters, prompt version, workflow version, dataset version, and evaluation configuration.

### TEST-PR-007: Test architecture boundaries

Tests must verify that Go, Python, and the frontend respect their ownership and communication boundaries defined in SPEC-005.

### TEST-PR-008: No false test claims

A test may only be reported as passed when it has actually executed and its result has been recorded.

## 4. Testing Architecture

SentinelAI testing is divided into six complementary layers.

| Layer | Purpose | Examples |
|---|---|---|
| Unit | Verify isolated logic | Evidence normalization, validation, scoring |
| Component | Verify a component with controlled dependencies | Go provider adapter, LangGraph node |
| Integration | Verify real service and persistence interactions | Go + PostgreSQL, Python + checkpoint store |
| Contract | Verify API and event compatibility | OpenAPI, JSON Schema, service communication |
| End-to-end | Verify complete user workflows | Create incident through RCA review |
| AI evaluation | Measure investigation quality | Root-cause accuracy, evidence precision |

Security and performance testing apply across these layers.

### 4.1 Test environment profiles

The test system must support:

**Profile A — Fast local tests**
- Unit tests.
- Component tests.
- Static analysis.
- Schema validation.
- No external provider dependencies.
- No mandatory model-server dependency.

**Profile B — Integration tests**
- PostgreSQL.
- Go backend.
- Python AI Engine.
- Mock observability providers where appropriate.
- Controlled model responses.

**Profile C — Full local stack**
- Podman Compose.
- PostgreSQL.
- Go backend.
- Python AI Engine.
- Next.js frontend.
- Grafana LGTM.
- OpenTelemetry Collector.
- Configured model provider when required.

**Profile D — AI evaluation**
- Versioned evaluation dataset.
- Selected model provider.
- Fixed evaluation configuration.
- Ground-truth records.
- Evaluation and comparison reports.

Tests must document their required profile and dependencies.

## 5. Test Pyramid and Coverage Strategy

### 5.1 Unit tests

Unit tests must cover isolated business logic without depending on external services.

Go examples:
- Incident lifecycle transitions.
- Service validation.
- Request validation.
- Provider query construction.
- Evidence normalization.
- Retry and timeout policy.
- Idempotency behavior.
- Event sequencing and serialization.
- Authorization decisions.

Python examples:
- Investigation state transitions.
- Planner output validation.
- Investigator input/output validation.
- Evidence aggregation.
- Evidence deduplication.
- Hypothesis validation.
- Supporting and contradicting evidence linkage.
- Investigation budget enforcement.
- Stop-condition evaluation.
- Checkpoint state serialization.

Frontend examples:
- Form validation.
- Incident state rendering.
- Evidence presentation.
- Hypothesis comparison.
- RCA report rendering.
- Loading, error, and empty states.
- SSE event handling.

Unit tests must avoid calling real LLMs or live observability systems.

### 5.2 Component tests

Component tests validate a component with controlled dependencies.

Examples:
- Loki adapter with an HTTP test server.
- Prometheus adapter with controlled API responses.
- Tempo adapter with controlled trace responses.
- LangGraph investigator node with a deterministic fake model.
- RCA report generator with structured hypothesis inputs.
- Go AI Engine client with simulated Python responses.
- Frontend SSE client with a controlled event stream.

Component tests must verify both successful and unsuccessful dependency behavior.

### 5.3 Integration tests

Integration tests verify interactions between actual application components.

Required scenarios:

- Go backend and PostgreSQL.
- Python AI Engine and PostgreSQL.
- LangGraph checkpoint persistence and recovery.
- Go-to-Python investigation dispatch and lifecycle coordination.
- Python observability adapter evidence retrieval (`Loki`, `Prometheus`, `Tempo`, `DeploymentAdapter`) and Go configuration/deployment lookups.
- Python-to-Go progress event publication.
- Go public API facade retrieving AI-owned investigation data.
- SSE event delivery and reconnection.
- Database migration and rollback behavior where supported.
- Idempotent investigation creation and resumption.

Tests must use isolated databases or schemas and clean up their test data safely.

### 5.4 Contract tests

Contract tests must validate:

- Public REST APIs against SPEC-008.
- Go-to-Python internal APIs (lifecycle dispatch, configuration/service lookups).
- Python-to-Go internal APIs (progress events, review state).
- Investigation event envelopes.
- Event type payload schemas.
- Evidence contracts from SPEC-007.
- Hypothesis contracts from SPEC-007.
- RCA report contracts from SPEC-007.
- API error envelopes.
- Pagination and idempotency behavior.

OpenAPI specifications and JSON Schema files are the machine-readable contract sources.

Contract tests must detect breaking changes before they are merged.

### 5.5 End-to-end tests

End-to-end tests must validate critical user journeys defined in SPEC-003 and SPEC-009.

Required MVP journeys:

1. Configure a model provider.
2. Configure an observability provider.
3. Register a service.
4. Create an incident.
5. Start an investigation.
6. Observe investigation progress.
7. Inspect collected evidence.
8. Inspect hypotheses and their evidence.
9. View an RCA report.
10. Submit a human review.
11. Resume an investigation after an interruption.
12. Cancel an active investigation.

At least one complete synthetic incident must be tested through the full UI-to-RCA workflow.

## 6. Technology-Specific Testing Requirements

### 6.1 Go backend

The Go backend must use the standard Go testing ecosystem.

Recommended tools:
- Go `testing` package.
- `httptest` for HTTP handler and adapter testing.
- `go test -race` for race detection.
- `go vet` for static checks.
- Testify where assertions or mocks improve readability.

Required verification:

- Domain rules and lifecycle transitions.
- API validation and error handling.
- Database repository behavior.
- Transaction boundaries.
- Outbox dispatch reliability.
- Idempotency.
- Concurrent request handling.
- Provider timeouts and cancellation.
- Bounded concurrency.
- Event ordering and sequence assignment.
- Authorization enforcement.
- Graceful shutdown.

Race detection should run in CI for relevant Go packages.

### 6.2 Python AI Engine

The Python AI Engine should use pytest as its primary test framework.

Recommended supporting tools:
- pytest-asyncio for asynchronous tests.
- Coverage.py or pytest-cov for coverage.
- HTTPX test client for FastAPI.
- LangGraph test patterns for graph execution and checkpoint recovery.
- Mocking or fake implementations for model and tool dependencies.

Required verification:

- State schema validation.
- Node input and output contracts.
- Conditional routing.
- Parallel investigator execution.
- Aggregation behavior.
- Hypothesis validation.
- Evidence reference integrity.
- Iteration and execution budget enforcement.
- Checkpoint persistence.
- Interrupt and resume.
- Cancellation.
- Retry behavior.
- Model timeout and unavailable-provider handling.
- Invalid model output handling.
- Prompt injection resistance.
- Tool allowlist enforcement.

No ordinary unit test should require a live external LLM.

### 6.3 Frontend

The frontend should use a test stack compatible with Next.js and TypeScript.

Recommended tools:
- Vitest or Jest for unit tests.
- React Testing Library for component behavior.
- Playwright for browser-based end-to-end tests.
- Accessibility checks integrated into component or browser tests.

Required verification:

- Route and navigation behavior.
- Form validation.
- API error presentation.
- SSE connection and reconnection.
- Duplicate event handling.
- Event sequence gaps and REST resynchronization.
- Partial evidence presentation.
- Report version selection.
- Review submission.
- Keyboard navigation and accessible controls.
- Safe rendering of untrusted telemetry and model-generated content.

### 6.4 Database

Database testing must verify:

- Migration correctness.
- Schema ownership and permission boundaries.
- Foreign key and uniqueness constraints.
- Transaction behavior.
- Idempotency constraints.
- Checkpoint persistence.
- Data consistency across interrupted operations.
- Query performance for expected MVP workloads.
- Backup and restore compatibility.

Go and Python must not bypass their schema ownership boundaries in tests.

## 7. Observability Provider Testing

Provider adapters must be tested independently of live observability infrastructure.

### 7.1 Loki adapter

Test:
- Successful log retrieval.
- Empty result sets.
- Malformed responses.
- Invalid query parameters.
- Timeout.
- Authentication failure.
- Rate limiting.
- Partial provider failure.
- Oversized responses.
- Redaction and normalization.

### 7.2 Prometheus adapter

Test:
- Successful instant queries.
- Successful range queries.
- Empty time series.
- Invalid PromQL.
- Malformed metric data.
- Timeout.
- Provider unavailability.
- Rate limiting.
- Large result sets.
- Timestamp and unit normalization.

### 7.3 Tempo adapter

Test:
- Trace retrieval.
- Empty trace results.
- Missing spans.
- Malformed trace structures.
- Partial trace data.
- Timeout.
- Provider unavailability.
- Trace and span relationship preservation.
- Trace metadata normalization.

### 7.4 Deployment adapter

Test:
- Deployment event retrieval within the incident window (`OBS-AC-023`).
- Empty deployment results (`limitations` recorded, not treated as failure).
- Invalid time-window rejection.
- Store/query error isolation.

### 7.5 Provider failure semantics

Tests must distinguish:

- Successful query with no results.
- Successful query with partial results.
- Failed query.
- Timed-out query.
- Provider unavailable.
- Unauthorized provider request.
- Invalid query.

A provider failure must never be interpreted as proof that the corresponding evidence does not exist.

## 8. Investigation Workflow Testing

The LangGraph workflow must be tested as a stateful system.

### 8.1 Workflow scenarios

Required tests:

- Normal investigation completion.
- Planner failure.
- Investigator failure.
- One investigator failing while others succeed.
- All investigators returning no evidence.
- Conflicting evidence.
- Duplicate evidence.
- Invalid hypothesis output.
- Missing evidence detection.
- Additional investigation iteration.
- Maximum iteration limit reached.
- Maximum tool-call budget reached.
- Execution timeout.
- Model unavailable.
- Invalid model response.
- Database interruption.
- Process restart during execution.
- Resume from a saved checkpoint.
- Cancellation during a running stage.
- Human review interruption and resumption.

### 8.2 State integrity

Tests must verify:

- Required state fields remain valid.
- State transitions follow SPEC-006.
- Checkpoints are persisted at required boundaries.
- Resumption does not repeat completed work unnecessarily.
- Repeated events do not corrupt state.
- Duplicate tool execution is controlled through idempotency.
- Large raw telemetry payloads are not unnecessarily stored in graph checkpoints.

### 8.3 Bounded execution

The workflow must enforce configured limits for:

- Maximum investigation iterations.
- Maximum tool calls.
- Maximum concurrent investigator tasks.
- Maximum evidence volume.
- Maximum model input size.
- Maximum execution duration.
- Model retry attempts.

Tests must prove that reaching a budget limit produces a controlled outcome rather than an infinite loop or uncontrolled resource consumption.

## 9. Synthetic Incident Evaluation Platform

A synthetic incident evaluation platform is mandatory for MVP.

Its purpose is to provide controlled, repeatable scenarios with known causes and expected evidence.

### 9.1 Evaluation dataset structure

Each synthetic incident scenario must contain:

| Field | Description |
|---|---|
| Scenario ID | Stable unique identifier |
| Scenario version | Dataset version |
| Title | Human-readable incident name |
| Description | Incident context |
| Service topology | Affected and dependent services |
| Incident window | Start and end timestamps |
| Ground-truth root cause | Known underlying cause |
| Expected evidence | Evidence expected to be discoverable |
| Supporting signals | Relevant logs, metrics, traces, deployments |
| Distractor signals | Plausible but unrelated evidence |
| Contradicting signals | Evidence that challenges incorrect hypotheses |
| Expected hypotheses | Correct and plausible alternative explanations |
| Expected investigation outcome | Conclusive or inconclusive |
| Difficulty | Basic, intermediate, advanced |
| Tags | Failure category and scenario characteristics |
| Timeout seconds | Optional fault-injection timeout override (`timeout_seconds`) |
| Expected provider errors | Optional fault-injection map (`expected_provider_errors`) |

Ground truth must be maintained separately from the telemetry exposed to the AI Engine.

The evaluation runner must not leak ground-truth answers into investigation prompts or tool responses.

### 9.2 Initial scenario categories

The initial dataset should cover:

1. Application exception spike.
2. Database connection exhaustion.
3. Slow database queries.
4. Memory pressure.
5. CPU saturation.
6. Increased request latency.
7. Dependency service outage.
8. Network-related failures.
9. Deployment regression.
10. Configuration regression.
11. Traffic surge.
12. Queue backlog.
13. Missing or incomplete telemetry.
14. Conflicting telemetry signals.
15. Multiple simultaneous contributing factors.

The initial release should include at least 15 versioned scenarios, with additional scenarios added as the evaluation framework matures.

### 9.3 Scenario execution

The evaluation runner must:

1. Load a versioned scenario.
2. Provision or select its synthetic telemetry.
3. Create a controlled incident.
4. Start an investigation.
5. Capture investigation events and tool executions.
6. Collect evidence and hypotheses.
7. Capture the generated RCA report.
8. Compare the output with ground truth.
9. Calculate evaluation metrics.
10. Produce a machine-readable result and human-readable summary.

The runner must record failed, incomplete, and timed-out runs rather than silently excluding them.

## 10. AI Evaluation Framework

AI evaluation is independent of ordinary unit and integration testing.

It measures whether SentinelAI performs useful, accurate, evidence-grounded investigations.

### 10.1 Root Cause Accuracy

Measures whether the final root-cause conclusion matches the known ground truth.

Evaluation must account for:
- Exact root cause.
- Semantically equivalent explanations.
- Partially correct conclusions.
- Incorrect primary cause.
- Multiple contributing causes.

A scenario-specific rubric should define acceptable equivalent explanations before evaluation.

### 10.2 Evidence Precision

Measures how much of the evidence cited by the investigation is relevant to the conclusion.

Conceptually:

Evidence Precision = Relevant Cited Evidence / Total Cited Evidence

### 10.3 Evidence Recall

Measures how much of the expected relevant evidence was discovered and used.

Evidence Recall = Relevant Expected Evidence Retrieved / Total Expected Relevant Evidence

Evaluation must account for scenarios where multiple evidence sources are valid alternatives.

### 10.4 Unsupported Claim Rate

Measures the proportion of factual RCA claims that lack sufficient supporting evidence.

Every material factual claim should be evaluated against:
- Evidence references.
- Evidence content.
- Source provenance.
- Temporal relevance.
- Logical connection to the conclusion.

Unsupported claims must be penalized even when the overall root cause happens to be correct.

### 10.5 Hypothesis Quality

Evaluate:
- Whether the correct hypothesis is generated.
- Whether plausible alternatives are considered.
- Whether contradicting evidence is recognized.
- Whether evidence references are valid.
- Whether hypotheses are ranked consistently with the available evidence.
- Whether uncertainty is represented appropriately.

### 10.6 Investigation Completion Rate

Measures the percentage of valid scenarios where the investigation reaches an appropriate terminal outcome.

An inconclusive result is acceptable when evidence is insufficient or required providers are unavailable.

The system must not improve its completion score by generating unsupported conclusions.

### 10.7 Tool Selection Accuracy

Evaluate whether investigators select appropriate evidence sources and queries for the incident context.

Examples:
- Querying deployment history for a deployment regression.
- Inspecting traces for request latency.
- Inspecting logs for exception patterns.
- Inspecting metrics for resource saturation.

### 10.8 Investigation Efficiency

Measure:
- Total investigation duration.
- Number of tool calls.
- Number of investigation iterations.
- Model calls.
- Input and output token usage, where available.
- Evidence volume.
- Retry count.

Efficiency must be evaluated alongside answer quality. A fast but incorrect investigation is not a successful result.

### 10.9 Recovery and Reliability

Measure:
- Successful checkpoint recovery.
- Successful resume after process interruption.
- Duplicate execution rate.
- Cancellation success.
- Terminal-state consistency.
- Recovery time.

### 10.10 Calibration and confidence

LLM-reported confidence must not be treated as a calibrated probability by default.

If confidence scores are exposed, their relationship with actual correctness must be measured empirically across a sufficiently large evaluation set.

No probability-based guarantee may be presented until calibration has been validated.

## 11. AI Evaluation Metrics and Initial Targets

The following are proposed initial targets for the MVP evaluation suite. They are engineering goals, not claims of guaranteed production accuracy.

Deterministic MVP scoring rules:
- `valid_evidence_reference_rate`: ratio of valid evidence ID references to total evidence ID references across `Hypothesis` and `RCAReport` (`1.0` when zero references).
- `unsupported_claim_rate`: proportion of material claims (`observed_facts`, `ranked_hypotheses`) lacking valid evidence references or referencing unknown evidence IDs.
- `evidence_precision`: `|cited_ids ∩ expected_ids| / |cited_ids|` (`1.0` when `cited_ids` is empty on an inconclusive scenario; penalizes citing `distractor_evidence_ids`).
- `root_cause_accuracy`: deterministic `1.0` (pass), `0.5` (partial), or `0.0` (fail) based on `status_matched`, `inconclusive_matched`, `keyword_match_ratio`, and hypothesis alignment (or pinned judge model/prompt in Profile D).

| Metric | Initial target |
|---|---:|
| Root-cause accuracy | ≥ 80% (≥ 12/15 scenarios on initial 15-scenario dataset) |
| Evidence precision | ≥ 85% |
| Evidence recall | ≥ 75% |
| Unsupported material claim rate | ≤ 10% |
| Valid evidence reference rate | 100% deterministic invariant (≥ 98% on live Profile D) |
| Investigation completion rate | ≥ 90% |
| Correct inconclusive handling | ≥ 90% (on ≥ 3 inconclusive scenarios in initial dataset) |
| Successful checkpoint recovery | 100% in defined recovery tests |
| Duplicate terminal outcomes | 0 in defined idempotency tests |

Targets must be evaluated over the versioned evaluation suite.

A metric must not be reported without its denominator, dataset version, number of completed runs, and relevant exclusions.

For small datasets, report the individual scenario results alongside aggregate metrics. Aggregate scores must not hide critical failures.

Targets may be revised through documented specification changes after baseline measurements.

## 12. Deterministic and Probabilistic Evaluation

### 12.1 Deterministic evaluation

Use deterministic tests for:
- Schema validation.
- API contracts.
- State transitions.
- Evidence ID integrity.
- Tool permissions.
- Budget enforcement.
- Idempotency.
- Checkpoint persistence.
- Report structure.
- Security boundaries.

These tests must not depend on probabilistic model behavior.

### 12.2 Probabilistic evaluation

Use controlled repeated runs for:
- Root-cause accuracy.
- Hypothesis quality.
- Evidence selection.
- Unsupported claims.
- Investigation efficiency.

Where practical:
- Use fixed model versions.
- Record temperature, inference `seed` (where supported), and other generation settings.
- Version prompts.
- Version workflow definitions.
- Use fixed scenario data.
- Run more than once when measuring variability.

The evaluation report must distinguish model variability from application defects.

### 12.3 Model and prompt regression

Every meaningful change to:
- Model provider.
- Model version.
- System prompt.
- Investigator prompt.
- Planner logic.
- Graph routing.
- Evidence aggregation.
- Hypothesis evaluation.
- RCA synthesis.

must trigger an appropriate regression evaluation.

The system must retain historical results to compare quality across versions.

## 13. Security Testing

Security testing must align with SPEC-011.

Required test areas:

- Authentication and session handling (`/api/v1/auth/*` rotation and expiry).
- Authorization enforcement and `AES-256-GCM` at-rest secret encryption.
- CSRF protection and CORS allowlist enforcement.
- Rate-limiting middleware (`429` responses) and `127.0.0.1` loopback port binding in `compose.yaml`.
- Input validation.
- SSRF protection.
- Redirect and DNS validation.
- Secret exposure and redaction.
- Internal service authentication.
- Database permission boundaries.
- Prompt injection through logs and traces.
- Malicious model output.
- Unsafe Markdown and HTML rendering.
- Arbitrary tool execution prevention.
- Resource exhaustion.
- Dependency vulnerability checks.
- Container image scanning.

Security tests must include adversarial telemetry containing instruction-like text. The AI Engine must treat it as untrusted evidence rather than executable instructions.

## 14. Performance and Resource Testing

Performance testing must establish baseline behavior for the intended local deployment profile.

### 14.1 Go API performance

Measure:
- API latency.
- Throughput.
- Concurrent request handling.
- Database connection usage.
- Memory consumption.
- CPU consumption.

The SPEC-002 target for normal API p95 latency remains applicable: 500 ms under the agreed local workload, excluding external provider and AI execution latency.

### 14.2 Investigation performance

Measure:
- End-to-end investigation duration.
- Time spent retrieving telemetry.
- Model inference duration.
- Parallel investigator execution time.
- Evidence aggregation time.
- Report generation time.

### 14.3 Resource limits

Measure application resource use under:
- Normal single-investigation workload.
- Multiple concurrent investigations within configured limits.
- Large evidence responses.
- Model provider latency.
- Provider timeout and retry conditions.

The test profile must document host specifications, container resource limits, model configuration, and dataset size. Bounded RSS/`tracemalloc` growth must be verified across sequential investigations (e.g., `N=10`).

### 14.4 Load testing

MVP load tests should focus on realistic local single-user usage rather than enterprise-scale throughput.

Concrete bounds aligned with `SPEC-008 v1.1 §14.4` and `SPEC-010 v1.1 §14.1`:
- Concurrent SSE connections: `10` concurrent streams without dropped lifecycle completion.
- Provider response cap: `5 MiB` maximum payload and `4` concurrent provider requests.
- Concurrent API requests and database contention within local single-user limits.

Performance regressions must be recorded against a baseline.

## 15. Test Data Management

### 15.1 Data separation

Maintain separate data for:
- Unit and component tests.
- Integration tests.
- End-to-end tests.
- Synthetic incident evaluation.
- Security testing.

### 15.2 Test data safety

- Never use production credentials in tests.
- Never commit real provider secrets.
- Avoid production telemetry in evaluation datasets.
- Use synthetic or sanitized telemetry.
- Keep ground truth separate from AI-visible evidence.
- Avoid personally identifiable information in fixtures.

### 15.3 Dataset versioning

Every evaluation dataset release must have:
- A version.
- A change history.
- Scenario identifiers.
- Scenario-level expected outcomes.
- Validation status.
- Compatibility information.

Changes to ground truth must be reviewed and documented.

### 15.4 Test result retention

Retain:
- Test run identifier.
- Source commit.
- Specification version.
- Test environment.
- Dataset version.
- Model and provider version.
- Prompt and workflow version.
- Execution configuration.
- Test results.
- Failure details.

Retention duration and storage implementation are defined by deployment and operational specifications.

## 16. Continuous Integration and Quality Gates

CI must run tests in increasing cost order.

### 16.1 Pull request checks

All test suites execute inside Podman containers (`podman compose run --rm ...`). PR CI uses Profile A/B with `DeterministicMockModelClient` (`TEST-AC-003`) without calling live external LLMs.

Required checks:

1. Formatting and linting (`ruff check`, `ruff format --check`).
2. Static analysis (`tsc --noEmit` for frontend).
3. Go unit tests (when Go control-plane is active).
4. Python unit, component, contract, security, and deterministic evaluation tests.
5. Frontend unit/component tests (`vitest run`) and production build (`next build`).
6. Contract and schema validation (OpenAPI 3.1 + JSON Schema Draft 2020-12).
7. Migration validation.
8. Relevant security checks (`SPEC-011 v1.1`).
9. Build verification.

### 16.2 Integration pipeline

Run:
- Database integration tests.
- Go/Python communication tests.
- Provider adapter tests.
- LangGraph checkpoint and recovery tests.
- SSE and event contract tests.

### 16.3 AI evaluation pipeline

AI evaluation must be separately identifiable from ordinary CI.

For relevant AI changes, run:
- A fast representative scenario subset.
- Evidence integrity checks.
- Unsupported-claim checks.
- Regression comparison.

A full evaluation suite may run on a scheduled or release pipeline because of inference cost and execution time.

### 16.4 Release gates

A release candidate must satisfy:

- Required deterministic tests pass.
- No unresolved critical security findings.
- API and event contracts validate.
- Database migrations validate.
- Required integration tests pass.
- Recovery and cancellation tests pass.
- AI evaluation targets are met, or deviations are explicitly reviewed and accepted.
- No unexplained regression in critical scenarios.

A failed quality gate must not be bypassed silently.

## 17. Recommended Repository Structure

```text
src/
├── api/
├── engine/
├── eval/
├── llm/
├── persistence/
├── providers/
├── schemas/
└── security/

contracts/
├── openapi/
└── schemas/

tests/
├── fixtures/
├── evaluation/
│   ├── baselines/
│   ├── reports/
│   └── README.md
└── test_*.py        # Unit, component, integration, contract, security, performance, eval

frontend/
└── tests/           # Component and end-to-end tests

backend/             # Planned Go control-plane tests when Go service is introduced
```

This is a logical organization. Existing repository conventions should be preserved where they provide equivalent separation.

## 18. Evaluation Report Requirements

Every AI evaluation run must generate a report containing:

- Evaluation run ID.
- Timestamp.
- Git commit.
- Dataset version.
- Model provider and model version.
- Prompt version.
- Workflow version.
- Evaluation configuration.
- Number of scenarios.
- Successful, failed, incomplete, and timed-out runs.
- Aggregate metric values.
- Scenario-level scores.
- Root-cause mismatches.
- Unsupported claims.
- Invalid evidence references.
- Missing expected evidence.
- Investigation duration and resource usage.
- Comparison with the previous baseline.
- Overall evaluation outcome.

Reports must distinguish:
- Application errors.
- Provider errors.
- Model errors.
- Evaluation/scoring errors.
- Genuine AI quality regressions.

## 19. Quality Ownership

| Area | Primary ownership |
|---|---|
| Go unit and integration tests | Backend |
| Python and LangGraph tests | AI Engine |
| Frontend tests | Frontend |
| API and event contracts | Shared, contract owners responsible for their services |
| Database migrations | Schema-owning service |
| Observability adapter tests | Python AI Engine (`src/providers/`) |
| AI quality evaluation | AI Engine |
| Synthetic incident dataset | Shared, with documented ground-truth ownership |
| Security testing | Shared engineering responsibility |
| CI pipeline | Repository engineering workflow |

All teams and components must maintain tests for the contracts they own.

## 20. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| TEST-AC-001 | A documented test strategy covers unit, component, integration, contract, and end-to-end testing. | `SPEC-012`, `docs/testing-guide.md` |
| TEST-AC-002 | Go backend unit tests run independently of live external providers. | Profile A (`go test` when active) |
| TEST-AC-003 | Python AI Engine tests run without requiring a live external LLM. | Profile A (`pytest -m "not integration"`) |
| TEST-AC-004 | Frontend tests cover loading, error, empty, and partial-result states. | Profile A (`vitest run`, `tsc --noEmit`, `next build`) |
| TEST-AC-005 | Public and internal API contracts are validated automatically. | Profile A (`test_spec012_contracts_and_performance.py`) |
| TEST-AC-006 | Event payloads are validated against their JSON Schemas. | Profile A (`jsonschema` Draft 2020-12 tests) |
| TEST-AC-007 | Database migrations and schema ownership boundaries are tested. | Profile B (`pytest -m integration`, Alembic) |
| TEST-AC-008 | Loki, Prometheus, Tempo, and Deployment adapters have success and failure-path tests. | Profile A (`tests/test_providers.py`) |
| TEST-AC-009 | Empty provider results are distinguishable from provider failures. | Profile A (`tests/test_providers.py`) |
| TEST-AC-010 | LangGraph workflow tests cover normal, failed, interrupted, resumed, and cancelled execution. | Profile A/B (`tests/test_engine.py`) |
| TEST-AC-011 | Investigation budgets are enforced and tested. | Profile A (`tests/test_engine.py`) |
| TEST-AC-012 | Duplicate dispatch and retry behavior are tested for idempotency. | Profile A (`tests/test_engine.py`) |
| TEST-AC-013 | SSE reconnect, duplicate events, and sequence-gap recovery are tested. | Profile A (`tests/test_api.py`) |
| TEST-AC-014 | A versioned synthetic incident evaluation dataset exists. | Profile A (`src/eval/scenarios.py` `v1.0.0`) |
| TEST-AC-015 | The initial evaluation dataset contains at least 15 scenarios. | Profile A (`tests/test_eval.py`) |
| TEST-AC-016 | Ground truth is not exposed to AI-visible investigation inputs. | Profile A (`tests/test_eval.py`) |
| TEST-AC-017 | The evaluation runner produces scenario-level and aggregate results. | Profile A/D (`src/eval/runner.py`) |
| TEST-AC-018 | Root-cause accuracy, evidence precision, evidence recall, and unsupported claim rate are measured. | Profile A/D (`src/eval/scorer.py`, `tests/test_eval.py`) |
| TEST-AC-019 | Evaluation results record model, prompt, workflow, and dataset versions. | Profile A/D (`EvaluationResult`, `EvaluationReport`) |
| TEST-AC-020 | AI regression evaluation can compare results with a previous baseline. | Profile A/D (`compare_with_baseline`) |
| TEST-AC-021 | Security tests cover the threats identified in SPEC-011. | Profile A (`tests/test_spec012_security.py`) |
| TEST-AC-022 | Performance tests record environment and workload configuration. | Profile A (`tests/test_spec012_contracts_and_performance.py`) |
| TEST-AC-023 | CI executes deterministic quality checks for relevant changes. | Profile A (Podman CI checks) |
| TEST-AC-024 | Release gates identify failed tests and unresolved critical security findings. | Profile A/D (`EvaluationReport.gate_passed`) |
| TEST-AC-025 | Evaluation reports distinguish application, provider, model, and scoring failures. | Profile A/D (`FailureCategory`) |
| TEST-AC-026 | Test data and evaluation fixtures do not contain committed production credentials. | Profile A (`tests/test_spec012_security.py`) |
| TEST-AC-027 | Test documentation explains how to run local, integration, and AI evaluation profiles. | `docs/testing-guide.md` |

## 21. Open Decisions

The following decisions must be resolved before or during implementation of the testing infrastructure.

| ID | Decision | Initial recommendation |
|---|---|---|
| TEST-OD-001 | Go assertion and mocking library | Standard testing first; Testify where useful |
| TEST-OD-002 | Python test framework | pytest |
| TEST-OD-003 | Frontend test framework | Vitest + React Testing Library |
| TEST-OD-004 | Browser E2E framework | Playwright |
| TEST-OD-005 | API contract validation tooling | OpenAPI 3.1-compatible validator |
| TEST-OD-006 | Evaluation report format | JSON results plus Markdown summary |
| TEST-OD-007 | Evaluation baseline storage | Version-controlled metadata and CI artifacts initially |
| TEST-OD-008 | Initial AI evaluation model | One explicitly configured model/provider |
| TEST-OD-009 | Repeated-run policy | Multiple runs for probabilistic regression measurements |
| TEST-OD-010 | CI platform | Select based on repository hosting and existing workflow |
| TEST-OD-011 | Performance testing tool | Select a lightweight HTTP load-testing tool |
| TEST-OD-012 | Evaluation dataset contribution process | Require scenario validation and ground-truth review |

These are implementation decisions and should not block the specification's overall testing architecture.

## 22. Dependencies and Cross-Specification Alignment

This specification depends on:

- SPEC-001: Product Vision and Scope.
- SPEC-002: Software Requirements Specification.
- SPEC-003: Use Cases and User Journeys.
- SPEC-004: Domain Model and Data Architecture.
- SPEC-005: System Architecture and Service Boundaries.
- SPEC-006: Investigation Workflow and LangGraph Design.
- SPEC-007: Evidence, Hypothesis and RCA Data Contracts.
- SPEC-008: API and Event Contracts.
- SPEC-009: UI/UX and Frontend Architecture.
- SPEC-010: Observability Integration Architecture.
- SPEC-011: Security Architecture and Threat Model.

The implementation must preserve the ownership, schemas, lifecycle transitions, and boundaries defined in those documents.

If a conflict is found, record it for review rather than silently changing another specification.

## 23. Traceability

Every requirement in this specification must map to:

- Its test category.
- Its responsible component.
- Its test case or evaluation scenario.
- Its expected result.
- Its execution profile.
- Its CI or release quality gate, where applicable.

A requirement is not considered verified solely because a corresponding test file exists. The test must execute and produce an observable result.

## 24. Change Management

Changes to test architecture, evaluation metrics, ground-truth methodology, quality thresholds, or release gates require documented review.

Changes that materially affect other specifications must be recorded and cross-referenced.

## 25. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-09 | Initial testing strategy and AI evaluation specification |
| 1.1 | 2026-12-09 | Align with SPEC-005–011 v1.1, SPEC-007 evaluation schemas, Python adapter ownership, deterministic scoring, and Podman execution profiles |