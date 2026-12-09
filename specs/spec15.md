# SPEC-015: Configuration Management and Environment Strategy

| Field | Value |
|---|---|
| Document ID | SPEC-015 |
| Title | Configuration Management and Environment Strategy |
| Version | 1.1 |
| Status | Approved for Implementation |
| Created | 2026-12-09 |
| Parent Specifications | SPEC-001 through SPEC-014 |
| Target Path | `docs/09-configuration/configuration-management-and-environment-strategy.md` |

---

## 1. Purpose

This specification defines how SentinelAI manages application configuration, environment-specific settings, provider connections, model settings, secrets, configuration validation, and configuration changes.

SentinelAI consists of multiple independently running components:

- Next.js frontend.
- Go backend.
- Python AI Engine.
- PostgreSQL.
- OpenTelemetry Collector.
- Grafana LGTM components.
- External observability providers.
- Local or remote model providers.

Each component requires configuration. Without a consistent strategy, configuration can become duplicated, inconsistent, insecure, and difficult to troubleshoot.

This specification establishes a unified configuration management strategy while preserving service ownership boundaries.

## 2. Objectives

The configuration system must:

1. Externalize environment-specific settings.
2. Separate ordinary configuration from secrets.
3. Define configuration ownership by service.
4. Support local development, automated testing, and self-hosted deployment.
5. Support configurable observability and model providers.
6. Validate configuration before services become ready.
7. Provide safe defaults for local deployments.
8. Prevent secrets from entering source control, frontend bundles, or logs.
9. Support configuration changes without unnecessary application rebuilds.
10. Provide predictable precedence and override behavior.
11. Document all supported configuration options.
12. Make configuration failures easy to diagnose.

## 3. Scope

### 3.1 In scope

- Configuration categories and ownership.
- Environment profiles.
- Configuration sources and precedence.
- Environment variables.
- Configuration files.
- Secret references and provisioning.
- Go backend configuration.
- Python AI Engine configuration.
- Next.js configuration.
- Database configuration.
- Model provider configuration.
- Observability provider configuration.
- Investigation execution limits.
- Configuration validation.
- Configuration lifecycle and reload behavior.
- Configuration documentation and examples.
- Configuration testing.

### 3.2 Out of scope

- Full secrets-management platform implementation.
- Enterprise configuration management services.
- Kubernetes ConfigMaps and Secrets.
- Multi-tenant configuration management.
- Dynamic remote configuration infrastructure.
- Distributed configuration databases.
- Application data migrations.
- Provider-specific integration implementation details already covered by SPEC-010.

## 4. Configuration Principles

### CFG-PR-001: Configuration is externalized

Environment-specific values must not be hardcoded into application logic.

### CFG-PR-002: Secrets are separate

Passwords, tokens, API keys, encryption keys, and other sensitive values must not be stored as ordinary configuration.

### CFG-PR-003: Explicit ownership

Each configuration setting must have one authoritative owning service.

### CFG-PR-004: Validate early

Required configuration must be validated during startup or before the relevant operation begins.

### CFG-PR-005: Secure defaults

Defaults must minimize accidental network exposure, credential exposure, and resource exhaustion.

### CFG-PR-006: Predictable precedence

When multiple configuration sources exist, the winning value must be deterministic and documented.

### CFG-PR-007: No silent configuration fallback

Invalid or unavailable configuration must produce a clear diagnostic rather than silently selecting an unintended provider or security mode.

### CFG-PR-008: Environment parity

Development, testing, and deployment environments should use the same configuration model, with environment-specific values supplied separately.

### CFG-PR-009: Minimal duplication

Shared configuration must not be independently redefined by Go and Python without a clear ownership boundary.

### CFG-PR-010: Reproducibility

The effective configuration relevant to an operation must be identifiable for debugging and evaluation, without exposing secrets.

## 5. Configuration Categories

Configuration must be classified by purpose.

### 5.1 Application configuration

Examples:
- Application name.
- Application version.
- Deployment environment.
- Log level.
- HTTP server port.
- Request timeout.
- Shutdown timeout.

### 5.2 Network configuration

Examples:
- Bind address.
- Public API URL.
- Internal service URL.
- CORS allowed origins.
- Internal service authentication settings.
- Proxy settings where explicitly supported.

### 5.3 Database configuration

Examples:
- PostgreSQL host.
- Port.
- Database name.
- Connection pool limits.
- Connection timeout.
- Migration behavior.
- TLS mode.
- Credential reference.

### 5.4 Provider configuration

Examples:
- Grafana URL.
- Loki endpoint.
- Prometheus endpoint.
- Tempo endpoint.
- Provider type.
- Query timeout.
- Maximum result size.
- Credential reference.

### 5.5 Model configuration

Examples:
- Model provider type.
- Model endpoint.
- Model identifier.
- Request timeout.
- Generation parameters.
- Maximum input and output token budgets.
- Concurrency limits.
- Retry policy.
- Credential reference.

### 5.6 Investigation configuration

Examples:
- Maximum investigation iterations.
- Maximum tool calls.
- Maximum evidence volume.
- Maximum execution duration.
- Maximum concurrent investigator tasks.
- Checkpoint interval or policy.
- Retry limits.

### 5.7 Observability configuration

Examples:
- OpenTelemetry Collector endpoint.
- Export protocol.
- Trace sampling configuration.
- Log level.
- Metric export interval.
- Export timeout.
- Telemetry enablement.
- Application service identity.

### 5.8 Security configuration

Examples:
- Authentication mode.
- Session settings.
- Internal service authentication.
- CORS and CSRF settings.
- Encryption key reference.
- Provider network allowlist.
- Secure cookie settings.

Security settings must follow SPEC-011 and must not be weakened through accidental development defaults in a network-accessible deployment.

## 6. Environment Strategy

SentinelAI must support the following environment profiles.

### 6.1 Development

Purpose: Local application development.

Characteristics:
- Detailed diagnostics.
- Configurable DEBUG logging.
- Local PostgreSQL.
- Local Grafana LGTM when required.
- Local model provider or explicitly configured compatible endpoint.
- Development-specific credentials.
- Relaxed developer convenience only where safe.
- Hot reload where supported.

Development configuration must not contain production credentials.

### 6.2 Test

Purpose: Automated unit, integration, contract, and end-to-end testing.

Characteristics:
- Isolated test database.
- Mock or controlled external providers.
- Deterministic configuration.
- Controlled model responses for ordinary tests.
- Separate secrets and test credentials.
- Explicit cleanup and isolation.
- No dependency on production systems.

### 6.3 Evaluation

Purpose: Repeatable AI investigation quality measurement.

Characteristics:
- Versioned evaluation dataset.
- Explicit model and provider selection.
- Recorded prompt and workflow versions.
- Fixed execution parameters where practical.
- Defined resource and iteration budgets.
- Ground-truth isolation.
- Recorded non-secret effective configuration.

Evaluation configuration must be distinguishable from ordinary test configuration.

### 6.4 Self-hosted deployment

Purpose: Normal local or private-network installation.

Characteristics:
- Secure default configuration.
- Explicit authentication policy.
- Persistent database and application data.
- Configurable provider connections.
- Configurable model endpoint.
- Controlled logging and telemetry export.
- Protected secret provisioning.
- Documented upgrade behavior.

### 6.5 Environment identification

Each service must identify its active environment through a common environment setting.

Suggested values:

- `development`
- `test`
- `evaluation`
- `staging`
- `production`

The term `production` includes a normal self-hosted installation, even if it is deployed on a single machine.

Services must validate against `AppEnvironment` and reject unsupported environment values.

## 7. Configuration Sources and Precedence

### 7.1 Supported configuration sources

The initial configuration system may use:

1. Application defaults.
2. Configuration files.
3. Environment variables.
4. Secret files or protected secret references.
5. Explicit runtime configuration managed through an authorized application interface, where supported.

Remote configuration services are not required for MVP.

### 7.2 Recommended precedence

For ordinary configuration, the precedence from lowest to highest is:

1. Built-in defaults.
2. Environment-specific configuration file.
3. Explicit configuration file override.
4. Environment variable override.

For sensitive values:

1. Secret reference or protected secret file is authoritative.
2. Environment-variable secret injection is permitted where required by deployment tooling.
3. Ordinary configuration files must not override a protected secret source.

The implementation must document the exact precedence and must not merge values ambiguously.

### 7.3 Conflicting sources

When two sources provide the same setting:

- The documented higher-priority source wins.
- The effective source should be identifiable in sanitized diagnostics.
- A warning may be emitted when multiple sources conflict.
- The secret value itself must never be logged.

### 7.4 Missing values

If a required setting is absent:
- Startup must fail if the service cannot operate safely.
- The error must identify the missing setting.
- The error must not reveal a secret value.

Optional settings may use documented defaults.

## 8. Configuration File Strategy

### 8.1 File formats

The initial implementation uses `.env` and environment variables (`pydantic-settings`) as the primary MVP source, with optional YAML support when configured.

The project must avoid introducing multiple competing configuration formats without a clear reason.

### 8.2 Configuration directory

Suggested organization:

```text
.
├── .env.example
├── src/
│   └── config.py
├── config/
│   └── schemas/
│       └── configuration.schema.json
├── docs/
│   └── configuration-reference.md
└── frontend/
```
```

Actual service-specific configuration files may reside within their owning service directories.

### 8.3 Example files

Committed example files must:
- Contain safe placeholder values.
- Explain required and optional fields.
- Never contain actual credentials.
- Avoid using misleading production-ready defaults.
- Include comments where configuration semantics are not obvious.

Local override files containing secrets must be excluded from source control.

## 9. Environment Variable Naming Convention

Use a consistent prefix and naming strategy.

Suggested prefixes:

| Component | Prefix |
|---|---|
| Python AI Engine (`AppConfig`) | `SENTINEL_` with `__` nested delimiter (e.g., `SENTINEL_APP_ENV`, `SENTINEL_DATABASE__URL`, `SENTINEL_MODEL__PROVIDER`, `SENTINEL_OTEL__ENABLED`) |
| Go backend (when active) | `SENTINEL_API_` |
| Frontend | `NEXT_PUBLIC_` only for browser-visible public values; `API_INTERNAL_URL` for server-side proxy |
| PostgreSQL | `POSTGRES_` for database container initialization settings |
| OpenTelemetry | `SENTINEL_OTEL__` (mapped to `OTEL_` semantics) |

Examples:

```dotenv
SENTINEL_APP_ENV=development
SENTINEL_HOST=0.0.0.0
SENTINEL_PORT=8000
SENTINEL_DATABASE__URL=sqlite+aiosqlite:////app/data/sentinel.db
SENTINEL_INTERNAL_TOKEN_FILE=/run/secrets/internal_token
SENTINEL_OTEL__ENABLED=false
```

These are illustrative examples, not a final mandatory variable inventory.

Variable names must be documented in a central configuration reference.

### 9.1 Naming rules

- Use uppercase letters.
- Use underscores between words.
- Include a service prefix where ownership is service-specific.
- Use consistent names for shared concepts.
- Avoid ambiguous abbreviations.
- Never encode secret values directly into variable names or configuration metadata.

## 10. Configuration Ownership

Each service owns its internal configuration.

### 10.1 Go backend (when active)

Go owns configuration for:

- Public API.
- HTTP server.
- Incident and service management.
- Authentication and authorization.
- Public `provider_configurations` metadata facade.
- Outbox and dispatch.
- Public SSE.
- Go database connection.
- Go telemetry instrumentation.
- Internal communication with Python.

### 10.2 Python AI Engine

Python owns configuration for:

- FastAPI server.
- LangGraph execution.
- AI model providers and credentials.
- Observability provider adapters (`loki`, `prometheus`, `tempo`, `deployment`), query limits, and credential decryption/use (`SPEC-005 ADR-001`).
- Investigation execution budgets.
- AI concurrency.
- Tool execution policies.
- Checkpoint persistence.
- Python database connection.
- Python telemetry instrumentation.
- Internal communication with Go.

### 10.3 Next.js frontend

The frontend owns configuration for:

- Public application URL.
- Public Go API base URL.
- UI feature settings.
- Browser telemetry settings.
- Public presentation defaults.

The frontend must never receive:
- Database credentials.
- Model API keys.
- Observability provider credentials.
- Internal service authentication secrets.
- Encryption keys.

### 10.4 PostgreSQL

PostgreSQL container initialization settings must be separated from runtime application database credentials.

Each service must use the database roles and schema permissions defined in SPEC-005 and SPEC-011.

### 10.5 Configuration ownership rule

A service may consume another service's public configuration contract but must not independently redefine or override its authoritative settings.

Cross-service configuration must be passed through an explicit interface.

## 11. Database Configuration

Database configuration must support:

- Host and port.
- Database name.
- Username or credential reference.
- Connection timeout.
- Maximum open connections.
- Maximum idle connections.
- Connection lifetime.
- TLS mode.
- Migration execution policy.

### 11.1 Separate database identities

Go and Python must use their own database identities and access boundaries.

Go must not receive Python's database credentials.

Python must not receive Go's database credentials.

### 11.2 Connection pool configuration

Connection pool defaults must be bounded for PostgreSQL (`pool_size=5`, `max_overflow=10`, `pool_timeout=30.0`, `pool_recycle=1800`; skipped for `sqlite+aiosqlite`).

The configuration must be compatible with:
- Local resource constraints.
- PostgreSQL connection limits.
- Expected concurrent investigations.
- Service scaling assumptions.

### 11.3 Migration configuration

Migration behavior must follow SPEC-013.

Runtime startup must not silently execute destructive database operations.

Production deployment must use an explicit and documented migration procedure.

## 12. Model Provider Configuration

The Python AI Engine owns model provider configuration.

### 12.1 Supported configuration properties

- Provider type.
- Endpoint URL.
- Model identifier.
- API credential reference, if required.
- Request timeout.
- Maximum retry attempts.
- Generation temperature.
- Top-p, where supported.
- Maximum output tokens.
- Context budget.
- Maximum concurrent requests.
- Streaming behavior, where supported.

### 12.2 Provider selection

The model provider must be explicitly configured.

The system must not silently switch from a local model to an external provider.

If fallback is introduced in the future:
- It must be explicitly enabled.
- The target provider must be configured.
- Data-transfer implications must be disclosed.
- The effective provider must be recorded for the investigation.
- Security requirements from SPEC-011 must apply.

### 12.3 Provider-specific parameters

Not all model providers support identical generation parameters.

The configuration system must distinguish:
- Common provider-independent settings.
- Provider-specific optional settings.

Unsupported settings must be validated or explicitly ignored according to documented behavior. Silent semantic changes are not acceptable.

### 12.4 Model configuration versioning

An investigation must be associated with enough non-secret model configuration metadata to reproduce or diagnose its execution.

Record, where applicable:
- Provider identifier.
- Model identifier.
- Endpoint identity without credentials.
- Generation parameter profile.
- Prompt version.
- Configuration version or fingerprint.

Do not persist API keys or secret values in investigation metadata.

## 13. Observability Provider Configuration

The Python AI Engine (`src/providers/`, `src/config.py`) owns external observability provider adapter execution, query limits, and credential decryption/use (`SPEC-005 v1.1 ADR-001`); Go (when active) owns the public `provider_configurations` management facade.

Supported initial providers:
- Loki.
- Prometheus.
- Tempo.
- Grafana.

Configuration should include:
- Provider type.
- Display name.
- Endpoint URL.
- Authentication method.
- Credential reference.
- Connection timeout.
- Query timeout.
- Result limits.
- TLS validation policy.
- Explicitly authorized network destination policy.

### 13.1 Multiple provider instances

The architecture should permit multiple provider instances where the data model and MVP scope support them.

Each provider configuration must have a stable identifier.

### 13.2 Credential protection

Provider credentials must be stored and managed according to SPEC-011.

Provider credentials must not be copied into frontend state, ordinary configuration files, or logs; only the owning backend/engine decrypts stored `AES-256-GCM` credentials via `SecretCipher`.

### 13.3 Configuration validation

Provider configuration must be validated before being marked usable.

Validation should distinguish:
- Invalid URL.
- Unsupported authentication mode.
- Missing credential.
- DNS or connection failure.
- TLS validation failure.
- Authentication failure.
- Provider health failure.

A connection failure must not cause a valid configuration to be silently replaced.

## 14. Investigation Execution Configuration

Investigation limits must be configurable and bounded.

Configuration must cover:

- Maximum concurrent investigations.
- Maximum investigator concurrency per investigation.
- Maximum iterations.
- Maximum tool calls.
- Maximum model calls where applicable.
- Maximum execution duration.
- Maximum evidence size.
- Maximum model input size.
- Maximum report output size.
- Retry limits.
- Provider query timeouts.
- Cancellation grace period.

### 14.1 Default values

Defaults must be conservative and suitable for local self-hosted operation.

Exact numeric values must be established through implementation testing and aligned with SPEC-006 and SPEC-013.

### 14.2 Validation rules

- Limits must have documented minimum and maximum values.
- Negative or invalid values must be rejected.
- Zero must have explicitly defined semantics.
- A configuration must not accidentally disable execution safeguards.
- Concurrent workload settings must consider host resource limits.

### 14.3 Runtime enforcement

Configuration values are not merely documentation. They must be enforced by the relevant Go or Python execution components.

## 15. Security and Secret Management

This section is governed by SPEC-011.

### 15.1 Secret categories

Secrets include:

- Database passwords.
- Model provider API keys.
- Observability provider tokens.
- Internal service credentials.
- Session signing secrets.
- Encryption keys.
- TLS private keys.

### 15.2 Permitted secret sources

MVP may support:

1. Podman secrets.
2. Protected mounted secret files.
3. Environment-variable injection where required.
4. An explicitly documented local development secret mechanism.

A full external secrets manager is not required for MVP.

### 15.3 Secret file convention

Where file-based secrets are used, support a `_FILE` configuration convention.

Example:

```dotenv
SENTINEL_MODEL__API_KEY_FILE=/run/secrets/model_api_key
SENTINEL_INTERNAL_TOKEN_FILE=/run/secrets/internal_token
```

The service reads the value from the protected file at startup (`SecretFileSettingsSource` + `/run/secrets/<field>`).

If both a direct secret variable and a secret-file reference are supplied, the loader must reject the ambiguous dual configuration with a `ValueError` rather than silently selecting one.

### 15.4 Secret restrictions

- Never commit actual secrets.
- Never place secrets in container images.
- Never expose secrets through `NEXT_PUBLIC_*`.
- Never log secret values.
- Never return secrets through public APIs.
- Do not store secret values in AI prompts or investigation state.
- Do not include secrets in configuration fingerprints.
- Restrict file permissions.
- Avoid placing credentials in command-line arguments.

### 15.5 Secret rotation

The system must document how credentials are changed.

MVP may use controlled service restart or reconfiguration for secret rotation.

Automatic rotation without restart is not mandatory.

### 15.6 Encryption keys

Encryption key storage, recovery, rotation (`SENTINEL_ENCRYPTION_KEYS` per `SPEC-013 v1.1 §8.4`), and loss behavior must follow SPEC-011.

Database encryption and application-level secret encryption must not assume that the encryption key can safely be stored alongside the encrypted data.

## 16. Frontend Configuration and Security

### 16.1 Public configuration

Only values required by the browser may be exposed to frontend code.

Examples:
- Public API URL.
- Public application name.
- Public telemetry enablement.
- Non-sensitive UI feature settings.

### 16.2 Server-side configuration

Server-side frontend configuration may include protected integration details only where necessary, but sensitive provider and database credentials must remain owned by their backend services.

### 16.3 Build-time versus runtime configuration

The implementation must distinguish:
- Build-time frontend configuration.
- Runtime server-side configuration.
- Browser-visible public configuration.

Changing a deployment URL must not unexpectedly require rebuilding the frontend unless the selected framework architecture explicitly requires it (`API_INTERNAL_URL` handles server-side proxy routing while `NEXT_PUBLIC_API_BASE_URL` configures browser-visible origins).

### 16.4 Frontend validation

The frontend must handle missing or invalid public configuration gracefully.

It must not display secret values or internal service credentials in error messages.

## 17. Configuration Validation

### 17.1 Validation stages

Configuration validation occurs at:

1. Startup.
2. Provider configuration creation or update.
3. Model configuration creation or update.
4. Runtime configuration changes, where supported.
5. Deployment preflight.

### 17.2 Validation categories

Validate:
- Type.
- Required presence.
- Allowed values.
- Numeric range.
- URL format.
- Cross-field dependencies.
- Security constraints.
- Resource compatibility.
- Credential availability.

### 17.3 Startup behavior

Each service must fail fast when a mandatory setting is invalid.

Startup diagnostics must identify:
- Configuration key.
- Validation category.
- Expected format or constraint.
- Remediation guidance.

Never include actual secret values in validation output.

### 17.4 Configuration schema

A machine-readable schema (`config/schemas/configuration.schema.json`) must be exported from `AppConfig.model_json_schema()`.

### 17.5 Unknown configuration keys

Unknown keys should produce a warning or validation failure according to the configuration contract.

The implementation must not silently accept misspelled security-sensitive or execution-limit settings.

## 18. Configuration Lifecycle and Change Management

### 18.1 Startup configuration

Configuration required for service initialization is loaded during startup.

### 18.2 Runtime configuration

Runtime configuration may be changed through an authorized backend interface where the owning specification supports it.

Examples:
- Adding an observability provider.
- Updating a model provider selection.
- Changing an investigation execution profile.

Runtime changes must be validated and persisted by the owning service.

### 18.3 Immutable and reloadable settings

Classify settings into:

**Startup-only**
- Bind address.
- Server port.
- Database credentials.
- Internal service authentication.
- Encryption key configuration.
- Core telemetry exporter initialization.

**Reloadable or runtime-managed**
- Provider configuration.
- Model selection.
- Investigation execution profile, where safe.
- Selected logging levels.
- Some operational thresholds.

A setting must not be described as reloadable unless the implementation supports safe propagation to active operations.

### 18.4 In-flight investigations

Configuration changes must not unpredictably alter already-running investigations.

At investigation creation or execution start, the system must capture the relevant effective configuration version or immutable execution profile.

The system must define whether each configuration change applies to:
- New investigations only.
- Future stages of active investigations.
- All active investigations after an explicit restart or cancellation.

The safe MVP default is to apply model and execution-profile changes to new investigations, while active investigations retain their captured configuration unless an explicit supported operation changes it.

### 18.5 Configuration versioning

Maintain a canonical SHA-256 non-secret configuration fingerprint (`compute_config_fingerprint`) persisted on `InvestigationState.config_fingerprint` at investigation start.

Fingerprints must exclude raw secrets and sensitive values.

### 18.6 Auditability

Security-sensitive configuration changes must produce audit events consistent with SPEC-011.

Examples:
- Authentication mode change.
- Internal service credential change.
- Provider credential update.
- Encryption key configuration change.
- Network allowlist change.
- Model endpoint change where it changes data-transfer behavior.

## 19. Configuration Documentation

The repository must include a configuration reference documenting:

- Setting name.
- Description.
- Owning service.
- Data type.
- Required or optional status.
- Default value.
- Allowed range or values.
- Secret classification.
- Configuration source.
- Reload behavior.
- Environment applicability.
- Related specification.

The reference must be generated from or validated against the actual configuration implementation where practical.

Every newly introduced configuration option must update the reference.

## 20. Recommended Repository Structure

```text
.
├── .env.example
├── src/
│   └── config.py
├── config/
│   └── schemas/
│       └── configuration.schema.json
├── docs/
│   └── configuration-reference.md
├── frontend/
└── backend/                 # Planned Go control-plane config when Go service is active
```

This structure is illustrative. Existing service ownership and repository conventions take precedence.

## 21. Testing Requirements

Configuration testing must include:

### 21.1 Unit tests

- Default resolution.
- Environment variable parsing.
- Type conversion.
- Required field validation.
- Numeric range validation.
- Precedence rules.
- Secret-file loading.
- Invalid URL detection.
- Unknown key handling.

### 21.2 Integration tests

- Go configuration loading.
- Python configuration loading.
- PostgreSQL credential configuration.
- Podman secret integration.
- Provider configuration validation.
- Model provider configuration validation.
- Environment profile selection.
- Runtime provider updates.

### 21.3 Security tests

- Secret values absent from logs.
- Secret values absent from error responses.
- No secrets in frontend bundles.
- No secrets in container images.
- Protected file access.
- Encryption key separation.
- Invalid security configuration rejected.
- Production authentication cannot be disabled through an unsafe default.

### 21.4 Configuration regression tests

Changes to configuration schemas or defaults must trigger relevant tests.

Configuration documentation and example files must remain consistent with the implementation.

## 22. Acceptance Criteria

| ID | Acceptance criterion | Owner | Verification |
|---|---|---|---|
| CFG-AC-001 | Configuration is externalized from application source code. | Shared | `src/config.py`, `.env.example` |
| CFG-AC-002 | Development, test, evaluation, staging, and production environments are distinguishable. | Shared | `AppEnvironment` tests in `test_spec015_config.py` |
| CFG-AC-003 | Configuration ownership is documented for Go, Python, frontend, and PostgreSQL. | Shared | `SPEC-015 §10`, `docs/configuration-reference.md` |
| CFG-AC-004 | Configuration precedence is deterministic and documented. | Shared | `SecretFileSettingsSource` tests |
| CFG-AC-005 | Required configuration is validated before a service becomes ready. | Shared | Fail-closed `AppConfig` tests |
| CFG-AC-006 | Invalid mandatory configuration produces actionable diagnostics. | Shared | `ValidationError` & secret-free error tests |
| CFG-AC-007 | Unknown configuration keys are not silently ignored without a documented policy. | AI Engine | `extra="forbid"` tests in `test_spec015_config.py` |
| CFG-AC-008 | Example configuration files contain no actual secrets. | Shared | `.env.example` scan in `test_spec015_config.py` |
| CFG-AC-009 | Secret-file references are supported for protected deployment secrets. | Shared | `*_FILE` & `/run/secrets` tests |
| CFG-AC-010 | Secret values are excluded from logs, error responses, and configuration fingerprints. | Shared | `compute_config_fingerprint` & log tests |
| CFG-AC-011 | Go and Python database credentials remain separated. | Shared | `SPEC-015 §11.1`, `SPEC-011` |
| CFG-AC-012 | Model provider configuration is owned by the Python AI Engine. | AI Engine | `ModelConfig` in `src/config.py` |
| CFG-AC-013 | External observability provider adapter execution and credentials are owned by Python (`SPEC-005 ADR-001`); Go owns the management facade. | AI Engine / Go | `ObservabilityConfig` & `SqlIntegrationStore` |
| CFG-AC-014 | Frontend configuration exposes only explicitly public values. | Frontend | `NEXT_PUBLIC_*` & `API_INTERNAL_URL` checks |
| CFG-AC-015 | Model provider fallback is not performed silently. | AI Engine | `ModelConfig` explicit provider tests |
| CFG-AC-016 | Investigation execution limits are configurable and bounded. | AI Engine | `ExecutionLimits` & `DatabaseConfig` tests |
| CFG-AC-017 | Invalid execution limits are rejected. | AI Engine | Bounds validation in `test_spec015_config.py` |
| CFG-AC-018 | Relevant configuration versions can be associated with investigations. | AI Engine | `InvestigationState.config_fingerprint` tests |
| CFG-AC-019 | In-flight investigation configuration behavior is documented and predictable. | AI Engine | In-flight fingerprint immutability test |
| CFG-AC-020 | Startup-only and reloadable configuration are distinguished. | Shared | `SPEC-015 §18.3`, `docs/configuration-reference.md` |
| CFG-AC-021 | Runtime configuration changes are validated and authorized by the owning service. | Shared | `SPEC-008` integration APIs & `SPEC-011` |
| CFG-AC-022 | Security-sensitive configuration changes generate appropriate audit events. | Shared | `AuditEvent` emission tests |
| CFG-AC-023 | Database migration behavior follows SPEC-013. | Shared | `src/persistence/migrations.py` |
| CFG-AC-024 | Configuration schemas and examples are tested. | Shared | `configuration.schema.json` sync test |
| CFG-AC-025 | Configuration documentation identifies ownership, defaults, constraints, and secret classification. | Shared | `docs/configuration-reference.md` |
| CFG-AC-026 | Configuration testing works without requiring production credentials or services. | QA / Shared | `test_spec015_config.py` in Podman |
| CFG-AC-027 | Configuration behavior is consistent across local Podman deployment profiles. | Operations | `compose.yaml` & `.env.example` |

## 23. Open Decisions

| ID | Decision | Initial recommendation |
|---|---|---|
| CFG-OD-001 | Configuration file format | `.env` + environment variables (`pydantic-settings`) for MVP; optional YAML |
| CFG-OD-002 | Go configuration library | Select a maintained library or standard-library implementation after evaluating requirements |
| CFG-OD-003 | Python configuration library | Pydantic Settings |
| CFG-OD-004 | Frontend runtime configuration strategy | Separate server-side runtime configuration from browser-visible values |
| CFG-OD-005 | Configuration schema format | JSON Schema |
| CFG-OD-006 | Secret provisioning | Podman secrets and protected mounted files |
| CFG-OD-007 | Configuration versioning | Non-secret version/fingerprint |
| CFG-OD-008 | Runtime configuration interface | Go-owned public API with service-specific ownership |
| CFG-OD-009 | Secret rotation | Controlled restart or supported runtime reload |
| CFG-OD-010 | Environment profile names | development, test, evaluation, production |
| CFG-OD-011 | Configuration documentation generation | Generate or validate reference from implementation |
| CFG-OD-012 | External secrets manager | Defer until an explicit deployment requirement exists |

These decisions may be finalized through implementation planning or ADRs. They do not authorize unnecessary infrastructure.

## 24. Cross-Specification Dependencies

This specification depends on:

- SPEC-002: Software Requirements Specification.
- SPEC-005: System Architecture and Service Boundaries.
- SPEC-006: Investigation Workflow and LangGraph Design.
- SPEC-008: API and Event Contracts.
- SPEC-010: Observability Integration Architecture.
- SPEC-011: Security Architecture and Threat Model.
- SPEC-013: Deployment, Operations and Lifecycle Management.
- SPEC-014: Internal Observability and Monitoring Architecture.

Important boundaries:

- SPEC-005 defines service ownership.
- SPEC-010 defines external provider integration behavior.
- SPEC-011 defines security and secret protection requirements.
- SPEC-013 defines deployment and operational procedures.
- SPEC-014 defines telemetry instrumentation and monitoring.
- SPEC-015 defines how configuration is represented, validated, supplied, and changed.

If conflicts are found, record them for review rather than silently changing another approved specification.

## 25. Traceability

Every configuration requirement must map to:

- Configuration key or configuration group.
- Owning service.
- Configuration source.
- Validation rule.
- Secret classification.
- Environment applicability.
- Test case.
- Related specification.

A setting is not considered implemented merely because it appears in an example file. It must be consumed, validated, and enforced by its owning component.

## 26. Change Management

Changes to configuration ownership, precedence, secret handling, environment strategy, or runtime reload behavior require documented review.

Material changes to security or deployment architecture must also update the relevant specification or ADR.

## 27. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-09 | Initial configuration management and environment strategy specification |
| 1.1 | 2026-12-09 | Align with SPEC-005 ADR-001 Python observability ownership, SENTINEL_ env convention, *_FILE secret conflict rejection, AppEnvironment enum, config_fingerprint, and PostgreSQL pool bounds |