# SPEC-013: Deployment, Operations and Lifecycle Management

| Field | Value |
|---|---|
| Document ID | SPEC-013 |
| Title | Deployment, Operations and Lifecycle Management |
| Version | 1.1 |
| Status | Approved for Implementation |
| Created | 2026-12-09 |
| Parent Specifications | SPEC-001 through SPEC-012 |
| Target Path | `docs/08-operations/deployment-and-operations.md` |

---

## 1. Purpose

This specification defines how SentinelAI is installed, configured, started, operated, monitored, backed up, upgraded, and recovered.

SentinelAI is designed as a self-hosted application. Its deployment must be practical for an individual developer running it locally while maintaining a clear path toward more capable environments.

The deployment strategy must prioritize:

1. Reproducible deployment.
2. Minimal operational complexity.
3. Persistent and recoverable data.
4. Explicit configuration and secret management.
5. Controlled startup and shutdown.
6. Service health visibility.
7. Safe database migrations.
8. Resource-aware operation.
9. Reliable backup and restoration.
10. Clear operational troubleshooting.

Podman Compose is the primary deployment mechanism for the MVP.

## 2. Scope

### 2.1 In scope

- Local Podman deployment.
- Podman Compose configuration.
- Deployment profiles.
- Container image construction.
- Environment configuration.
- Secret provisioning.
- Network and port configuration.
- Persistent storage and volumes.
- Service startup and shutdown.
- Health and readiness checks.
- Database migrations.
- Backup and restoration.
- Application upgrades.
- Resource management.
- Logging and operational diagnostics.
- Retention and cleanup.
- Failure recovery.
- Operational documentation.

### 2.2 Out of scope

- Kubernetes deployment for MVP.
- Managed cloud infrastructure.
- Multi-region deployment.
- Enterprise high availability.
- Automated cluster orchestration.
- Production autoscaling.
- Service mesh.
- Complex distributed backup infrastructure.
- Fully automated disaster recovery orchestration.

These may be introduced through future architecture decisions.

## 3. Deployment Principles

### OPS-PR-001: Self-hosted first

SentinelAI must operate within infrastructure controlled by its operator.

### OPS-PR-002: Reproducibility

A documented deployment procedure must produce a predictable environment from version-controlled configuration and container images.

### OPS-PR-003: Explicit persistence

Application state, investigation checkpoints, and observability data must not depend on ephemeral container filesystems.

### OPS-PR-004: Safe lifecycle management

Restarting, upgrading, or stopping services must not silently destroy user data or investigation state.

### OPS-PR-005: Resource awareness

The default local deployment must be practical on a developer workstation with constrained CPU, RAM, GPU, and disk resources.

### OPS-PR-006: Separation of configuration and secrets

Non-sensitive configuration and sensitive credentials must be handled separately.

### OPS-PR-007: Health-driven operations

Service health and readiness must be observable through documented endpoints and deployment checks.

### OPS-PR-008: Avoid premature infrastructure

Do not introduce Kubernetes, Kafka, Redis, or external orchestration systems unless an approved ADR justifies them.

### OPS-PR-009: Portable deployment configuration

Keep application configuration independent of Podman-specific implementation details wherever practical.

## 4. Deployment Architecture

### 4.1 Core services

The MVP deployment consists of the following application components:

| Component | Responsibility | Deployment |
|---|---|---|
| Frontend | Next.js application | Container |
| Backend | Go REST API and gateway | Container |
| AI Engine | Python FastAPI and LangGraph | Container |
| PostgreSQL | Application and AI persistence | Container |
| Grafana | Observability visualization | Container |
| Prometheus | Metrics storage | Container |
| Loki | Log storage | Container |
| Tempo | Trace storage | Container |
| OTel Collector | Telemetry collection | Container |
| Local model provider | LLM inference | Prefer host-side initially |

Grafana LGTM components are optional for deployments that use an existing compatible observability environment.

The model provider must be independently configurable.

### 4.2 Logical deployment topology

```mermaid
flowchart TB
    U[Browser]
    FE[Next.js Frontend]
    GO[Go Backend]
    PY[Python AI Engine]
    DB[(SQLite / PostgreSQL)]
    LG[Grafana LGTM]
    OT[OTel Collector]
    LM[Host Model Provider]

    U --> FE
    FE --> GO
    GO <--> PY
    GO <--> DB
    PY <--> DB
    PY --> LG
    PY --> LM
    OT --> LG
```

The diagram represents logical responsibilities, not mandatory network connectivity for every deployment profile.

### 4.3 Service ownership

Deployment must preserve SPEC-005 ADR-001 boundaries:

- Go (when active) owns public application APIs, `provider_configurations` metadata, `services`, and `deployments`.
- Python owns AI workflow execution, LangGraph checkpoints, LGTM observability adapters (`Loki`, `Prometheus`, `Tempo`, `DeploymentAdapter`), and observability credential decryption/use.
- Next.js owns the user interface.
- Persistence supports default local SQLite (`sentinel_data`) and optional PostgreSQL (`postgres` profile, `postgres_data`) in separately owned schemas.
- Model and observability provider credentials are configured for and used by the Python AI Engine.

No service may bypass these boundaries merely because it shares a deployment network.

## 5. Deployment Profiles

The Compose configuration must support multiple profiles to avoid requiring every component for every use case.

### 5.1 Core profile

Purpose: Run the essential SentinelAI backend.

Services:
- PostgreSQL.
- Go backend.
- Python AI Engine.

Use cases:
- Backend development.
- API testing.
- Workflow testing.
- Local integration testing.

The frontend and observability stack are not required.

### 5.2 Web profile

Purpose: Run the application with its user interface.

Services:
- Core profile.
- Next.js frontend.

Use cases:
- Normal application usage.
- UI development.
- End-to-end testing.

### 5.3 Observability profile

Purpose: Run a local Grafana LGTM environment.

Services:
- Grafana.
- Prometheus.
- Loki.
- Tempo.
- OpenTelemetry Collector.

Use cases:
- Local synthetic incidents.
- Observability integration development.
- End-to-end investigation testing.

### 5.4 Full profile

Purpose: Run the complete local SentinelAI environment.

Services:
- Core.
- Web.
- Observability.

The model provider remains independently configurable and may run on the host.

### 5.5 External observability profile

Purpose: Connect SentinelAI to an already-running observability environment.

Requirements:
- Do not require local Grafana LGTM containers.
- Allow administrator-configured provider endpoints.
- Validate connectivity.
- Preserve the security requirements of SPEC-011.
- Make provider selection explicit.

### 5.6 Profile behavior

- Profiles must not create duplicate databases or duplicate application services.
- All profiles must use compatible configuration.
- A service must not depend on a container that is absent from the selected profile.
- Profile startup and shutdown instructions must be documented.
- Optional services must not prevent the core application from starting unless they are mandatory dependencies for the selected operation.

## 6. Containerization Requirements

### 6.1 Go backend

The Go backend must:

- Use a reproducible build.
- Use a multi-stage container build where practical.
- Run as a non-root user.
- Expose only required ports.
- Read configuration through supported environment variables or mounted configuration.
- Handle SIGTERM and SIGINT gracefully.
- Close database connections and stop background workers during shutdown.
- Expose health and readiness endpoints.

### 6.2 Python AI Engine

The Python AI Engine must:

- Use a reproducible Python dependency environment.
- Pin or lock dependencies.
- Use a multi-stage or otherwise minimal production image where practical.
- Run as a non-root user.
- Handle shutdown signals.
- Stop accepting new investigations during graceful shutdown.
- Complete or safely checkpoint active work within the configured shutdown grace period.
- Persist LangGraph state outside the container filesystem.
- Expose health and readiness endpoints.

### 6.3 Next.js frontend

The frontend must:

- Use a production build.
- Avoid development-server deployment for normal use.
- Run with the minimum necessary privileges.
- Avoid embedding secrets in browser-delivered assets.
- Use configurable backend API routing.
- Support graceful container shutdown.

### 6.4 PostgreSQL

PostgreSQL must:

- Use a persistent named volume.
- Use explicit database credentials.
- Avoid default production passwords.
- Support application and AI service database roles.
- Persist data across container recreation.
- Support documented backup and restore procedures.
- Use health checks to establish readiness.

### 6.5 Container image standards

All first-party images must:

- Be reproducibly buildable.
- Use pinned base image versions or approved version ranges.
- Avoid embedding secrets.
- Avoid unnecessary packages.
- Use a non-root user (`sentinel` UID `10001` for Python AI Engine; `node` UID `1000` for Next.js) where practical.
- Use `:Z` SELinux volume labels for rootless Podman bind mounts and avoid broad host filesystem mounts; non-development profiles should use immutable/read-only application code mounts.
- Provide documented exposed ports.
- Include health checks where appropriate.
- Be identifiable by application version or commit.

Production deployment must not rely on an unqualified `latest` tag.

## 7. Configuration Management

### 7.1 Configuration categories

Configuration is divided into:

**Application configuration**
- Application environment.
- Public API base URL.
- Internal service URLs.
- Database connection settings.
- Logging level.
- Timeouts.
- Concurrency limits.
- Investigation budgets.

**Observability configuration**
- Loki endpoint.
- Prometheus endpoint.
- Tempo endpoint.
- Grafana endpoint.
- Provider authentication configuration.
- Query limits and timeouts.

**AI configuration**
- Model provider type.
- Model endpoint.
- Model identifier.
- Generation parameters.
- Model timeouts.
- Token limits.
- Retry settings.

**Deployment configuration**
- Exposed ports.
- Persistent volume names.
- Container resource limits.
- Network names.
- Deployment profile.

### 7.2 Environment files

The repository must provide:

- `.env.example` containing documented non-secret configuration examples.
- A documented local configuration file workflow.
- A clear distinction between mandatory and optional variables.
- Validation for missing or invalid configuration.

Actual secret-bearing environment files must not be committed.

### 7.3 Configuration validation

Services must validate configuration during startup.

Examples:
- Invalid database URL.
- Missing internal service authentication credentials.
- Invalid provider endpoint.
- Unsupported model provider.
- Invalid timeout or concurrency values.
- Invalid resource or execution budget settings.

Invalid mandatory configuration must cause a clear startup failure rather than silent fallback.

### 7.4 Configuration changes

Configuration changes must follow documented restart or reload requirements.

The system must not imply that a configuration change has taken effect until the owning service has successfully applied it.

## 8. Secret Management

Secret management must align with SPEC-011.

### 8.1 Secret categories

Examples include:

- PostgreSQL passwords.
- Go-to-Python service credentials.
- Python-to-Go service credentials.
- Observability provider credentials.
- Model provider API keys.
- Session signing or encryption keys.
- Data encryption keys.

### 8.2 Secret provisioning

For local deployment, supported mechanisms may include:

- Podman secrets.
- Protected local secret files.
- Environment variables for development-only scenarios.

The selected mechanism must be documented for each deployment profile.

### 8.3 Secret handling requirements

- No secrets in Git.
- No secrets embedded in container images.
- No secrets in frontend bundles.
- No secrets in normal application logs.
- No secrets in error messages.
- No shared credential across unrelated service boundaries.
- Secret rotation must be documented.
- Secret changes must be applied through the owning service.

### 8.4 Encryption key management

Where application-managed encryption is used for stored provider credentials:

- Where application-managed encryption (`AES-256-GCM`) is used for stored provider credentials, retain rotated keys in `SENTINEL_ENCRYPTION_KEYS` across backup windows so historical archives remain decryptable.
- Key backup and recovery requirements must be documented.
- Losing the key must not be silently interpreted as successful recovery; restore verification must test decryption of stored credentials.
- Key rotation must have a defined procedure.
- Encryption implementation must be aligned with SPEC-011.

## 9. Networking and Port Management

### 9.1 Network isolation

The deployment must use dedicated application networks.

Requirements:
- Only the frontend and required public gateway should be exposed to the host by default.
- PostgreSQL must not be publicly exposed by default (bind `127.0.0.1:5432:5432` or keep internal-only).
- Python AI Engine must remain internal in multi-tier network deployments (or `127.0.0.1`-bound locally).
- Internal Go/Python communication must use authenticated service requests.
- Observability services must expose only necessary ports.
- Model provider connectivity must be configurable.

### 9.2 Port configuration

All host-exposed ports must be configurable.

The documentation must identify:
- Service name.
- Default port.
- Whether the port is host-exposed.
- Whether the service is internal-only.
- Whether TLS or authentication is required.

### 9.3 Host-side model providers

The initial deployment should prefer running the model provider outside the Compose stack.

Examples include:
- Ollama.
- LM Studio.
- Other compatible local model servers.

Requirements:
- The model endpoint must be configurable (e.g., `http://host.containers.internal:11434` via `extra_hosts: ["host.containers.internal:host-gateway"]`).
- The AI Engine must not assume that `localhost` refers to the host machine.
- Host connectivity must be documented for Podman on the supported operating environments (including `OLLAMA_HOST` bind/firewall considerations).
- The endpoint must be validated before an investigation starts.
- External model access must be explicit.
- No automatic external-provider fallback may occur without configured authorization.

On Windows with WSL2 and Podman, the model endpoint must be tested from inside the actual AI Engine container. Host and container network behavior must not be assumed to be identical.

### 9.4 Network-accessible deployments

Deployments exposed beyond the local machine must follow SPEC-011 authentication and transport security requirements.

A reverse proxy may provide TLS termination.

The default local configuration must not unintentionally expose administrative or internal service endpoints to the network.

## 10. Persistent Storage and Volumes

### 10.1 Persistent data

The deployment must identify persistent storage for:

- Default local SQLite database (`sentinel_data` mounted at `/app/data/sentinel.db`).
- PostgreSQL application data (`postgres_data` when `postgres` profile is active).
- LangGraph checkpoints.
- Grafana configuration and dashboards where required.
- Prometheus time-series data.
- Loki log data.
- Tempo trace data.
- Application-managed backup files, if enabled.

### 10.2 Volume naming

Volumes must use stable, documented names.

Example:

```text
sentinel-postgres-data
sentinel-grafana-data
sentinel-prometheus-data
sentinel-loki-data
sentinel-tempo-data
sentinel-backups
```

Actual names may differ but must be consistent across deployment documentation and Compose configuration.

### 10.3 Volume lifecycle

- Container recreation must not delete persistent data.
- Normal stop operations must preserve all volumes.
- Application upgrades must not implicitly reset volumes.
- Destructive reset procedures must be explicit.
- Backup and restore procedures must be available before production-like usage.
- Volume cleanup must distinguish disposable caches from persistent application state.

### 10.4 Storage monitoring

Operators must be able to identify:
- PostgreSQL storage consumption.
- Checkpoint storage consumption.
- Observability storage consumption.
- Backup storage consumption.
- Available host disk space.

Storage exhaustion must be documented as an operational failure scenario.

## 11. Startup and Shutdown Lifecycle

### 11.1 Startup ordering

Services must declare dependencies and readiness requirements.

Expected startup sequence:

1. PostgreSQL starts.
2. PostgreSQL becomes ready.
3. Required database migrations execute.
4. Go backend becomes ready.
5. Python AI Engine becomes ready.
6. Frontend becomes available.
7. Optional observability components become available.

This is a logical sequence, not a requirement that every service must start strictly one after another.

Compose dependency declarations must not be treated as a substitute for application-level retry and readiness handling.

### 11.2 Startup resilience

- Temporary database unavailability must not cause uncontrolled restart loops.
- Internal service connection failures must be visible.
- Optional provider unavailability must not prevent unrelated application functions from working.
- Invalid mandatory configuration must produce actionable errors.
- Startup failures must be diagnosable through logs and health endpoints.

### 11.3 Graceful shutdown

During shutdown:

1. Stop accepting new public work where appropriate.
2. Stop dispatching new investigation tasks.
3. Notify active workflows of shutdown where supported.
4. Allow safe checkpointing.
5. Persist relevant execution state.
6. Close database connections.
7. Stop background workers.
8. Exit within a documented grace period.

If an investigation cannot finish before shutdown, it must remain recoverable from persisted state (transitioned to `PAUSED` during graceful shutdown).

On startup after an ungraceful crash (`SIGKILL` or power loss), `recover_interrupted()` must reconcile stale `RUNNING`/`QUEUED` investigations deterministically according to `SENTINEL_STARTUP_RECOVERY_MODE` (`resume` from valid checkpoint or `pause` to `PAUSED`; `FAILED` if checkpoint state is corrupt).

A container restart must not silently mark an unfinished investigation as successfully completed.

### 11.4 Restart behavior

The system must support:
- Individual service restart.
- Full stack restart.
- Host restart recovery.
- Database restart recovery.
- Python AI Engine restart recovery.

Investigation state and business data must remain consistent after supported restart scenarios.

## 12. Health Checks and Readiness

Health semantics must align with SPEC-008.

### 12.1 Liveness

Liveness indicates whether a service process is alive and able to continue running.

It must not depend on every external integration being available.

### 12.2 Readiness

Readiness indicates whether a service can accept its intended workload.

It may include:
- Required database connectivity.
- Required configuration.
- Internal dependency availability where necessary.
- Successful initialization.

Optional integrations must not automatically make the entire service unready.

### 12.3 Health endpoint expectations

| Service | Health requirement |
|---|---|
| Go backend | Liveness (`/healthz`) and readiness (`/readyz`) |
| Python AI Engine | Liveness (`/healthz`, `200`) and readiness (`/readyz` and `/api/v1/health`, `200`/`503`) |
| PostgreSQL | Database readiness check |
| Frontend | Process and serving health |
| Grafana | Service health |
| Prometheus | Service health |
| Loki | Service health |
| Tempo | Service health |
| OTel Collector | Component health where supported |

Health endpoints must not expose secrets, credentials, or sensitive configuration.

### 12.4 Dependency health

The application should expose dependency status in a controlled operational view.

Examples:
- Database available.
- AI Engine available.
- Model provider reachable.
- Observability providers reachable.

A failed optional model provider should be represented as a provider health issue rather than a misleading application-wide crash.

## 13. Database Migrations

### 13.1 Schema ownership

Migration ownership must follow SPEC-005:

- Go owns `sentinel_app`.
- Python owns `sentinel_ai`.
- Python owns the LangGraph checkpoint schema.

Each service must maintain its own migration history.

### 13.2 Migration requirements

- Migrations must be versioned.
- Migrations must be reproducible.
- Migration execution must be documented.
- Migration failures must stop the relevant deployment from reporting readiness.
- Migration history must be recorded.
- Migration scripts must be tested against representative database versions.
- Destructive migrations require explicit review.

### 13.3 Migration execution

The deployment must define whether migrations run:

- As a dedicated one-shot migration service, or
- Through an explicit migration command executed before application startup.

Application containers must not independently race to execute the same migration set; serialize migrations via pre-start one-shot execution or database advisory/file lock (`run_migrations_locked`).

### 13.4 Compatibility

Database migrations should support safe application upgrades.

Where practical, use an expand-and-contract strategy:

1. Add compatible schema elements.
2. Deploy code that supports old and new structures.
3. Migrate data if required.
4. Remove obsolete structures in a later release.

Automatic rollback of destructive database migrations must not be assumed.

## 14. Backup Strategy

Backup and recovery are mandatory operational capabilities.

### 14.1 Backup scope

A complete SentinelAI backup must consider:

- PostgreSQL application data.
- AI-owned records.
- LangGraph checkpoint data.
- Required application configuration.
- Secret encryption keys, where applicable.
- Required provider configuration.
- Relevant deployment metadata.

Observability data may use a separate retention and backup policy because it can be regenerated or sourced externally in some deployments.

### 14.2 Backup consistency

The backup process must preserve relationships between:
- Incident records.
- Investigation records.
- Evidence.
- Hypotheses.
- RCA reports.
- Human reviews.
- LangGraph checkpoints.

A backup must not restore an inconsistent state in which the application references unavailable workflow state without documenting the limitation.

### 14.3 Backup methods

Supported approaches may include:
- SQLite online atomic backup (`sqlite3.Connection.backup()`) for the default local `sentinel_data` profile.
- PostgreSQL transactional logical backups (`pg_dump --single-transaction`) for the `postgres` profile.
- Coordinated database snapshots with SHA-256 integrity manifests.
- Separate encrypted backup archives.

The initial implementation should prefer a simple, documented SQLite/PostgreSQL atomic backup approach.

### 14.4 Backup requirements

- Backup commands must be documented.
- Backup files must be stored outside the database container filesystem.
- Backup access must be restricted.
- Backup encryption must follow SPEC-011 where required.
- Backup success and failure must be visible.
- Backup timestamps and application versions must be recorded.
- Retention policy must be configurable.
- Backups must not silently overwrite the only known-good backup.

### 14.5 Restore testing

A backup is not considered valid merely because a backup command succeeded.

Restore tests must verify:
- Backup archive SHA-256 checksum integrity before touching the target database.
- Database integrity.
- Schema availability.
- Application startup.
- Investigation retrieval.
- RCA report retrieval.
- `AES-256-GCM` decryption of stored `provider_configurations` credentials (explicitly failing if the encryption key is missing or mismatched).
- Checkpoint recovery where supported.

The documented procedure must include a full restore test.

## 15. Recovery and Disaster Scenarios

The deployment must document expected behavior for:

| Failure | Expected response |
|---|---|
| Go backend restart | Application API recovers without data loss |
| Python AI Engine restart | Persisted investigations remain recoverable |
| PostgreSQL restart | Services reconnect using bounded retry |
| Model provider unavailable | Investigation reports controlled provider failure |
| Loki unavailable | Log evidence retrieval reports provider failure |
| Prometheus unavailable | Metric retrieval reports provider failure |
| Tempo unavailable | Trace retrieval reports provider failure |
| Host restart | Persistent services recover from volumes |
| Container recreation | Persistent state remains intact |
| Disk exhaustion | Controlled error and actionable diagnostics |
| Invalid configuration | Startup failure with clear explanation |
| Corrupted database backup | Restore validation fails before acceptance |

Recovery procedures must avoid destructive automatic resets.

## 16. Upgrade and Version Management

### 16.1 Application versioning

Each release must identify:
- SentinelAI application version.
- Go backend image version.
- Python AI Engine image version.
- Frontend image version.
- Database migration version.
- Required configuration version.
- Compatibility information.

### 16.2 Upgrade procedure

A documented upgrade must include:

1. Review release notes.
2. Verify compatibility requirements.
3. Confirm available disk space.
4. Create a backup.
5. Stop or quiesce relevant application activity if necessary.
6. Pull or build the target images.
7. Execute migrations.
8. Start updated services.
9. Verify readiness.
10. Perform smoke tests.
11. Confirm investigation and report access.
12. Record upgrade outcome.

### 16.3 Rollback

Rollback must distinguish:
- Container image rollback.
- Configuration rollback.
- Database rollback.
- Data restoration.

A previous application image may not be compatible with a migrated database.

Database rollback must use a documented compatible migration strategy or restoration from a verified backup.

### 16.4 Version compatibility

The deployment must prevent unsupported combinations of:
- Go backend and Python AI Engine.
- Frontend and public API.
- Database schema and application code.
- Event producers and event consumers.

Compatibility must be documented or validated during startup.

## 17. Logging and Operational Diagnostics

### 17.1 Application logs

All services must emit structured logs.

Logs should include:
- Timestamp.
- Severity.
- Service name.
- Application version.
- Request ID.
- Correlation ID where applicable.
- Investigation ID where applicable.
- Error category.

### 17.2 Sensitive data

Operational logs must not contain:
- Passwords.
- API keys.
- Authorization headers.
- Session tokens.
- Encryption keys.
- Unredacted sensitive telemetry.
- Unnecessary personal information.

### 17.3 Diagnostic information

Operators must be able to diagnose:
- Service startup failures.
- Database connectivity failures.
- Internal API failures.
- Model provider failures.
- Observability provider failures.
- Migration failures.
- Investigation dispatch failures.
- Checkpoint recovery failures.
- Resource exhaustion.

### 17.4 Support bundle

A future operational capability may generate a sanitized diagnostic bundle containing:
- Application versions.
- Service health.
- Configuration keys without secret values.
- Recent error summaries.
- Migration status.
- Resource statistics.

It must not export credentials or raw sensitive telemetry.

## 18. Retention and Cleanup

Retention must be configurable and documented.

### 18.1 Data categories

Define separate retention policies for:
- Incidents.
- Investigation records.
- Evidence metadata.
- Raw evidence snippets.
- RCA reports.
- Human reviews.
- LangGraph checkpoints.
- Application logs.
- Audit logs.
- Prometheus data.
- Loki data.
- Tempo data.
- Backup archives.

### 18.2 Retention rules

- Retention must not silently delete active investigation state.
- Data required for report integrity must be preserved.
- Deletion must respect relationships and referential integrity.
- Backup retention must be independent of live data retention.
- Audit retention must align with SPEC-011.
- Observability retention must be configurable to control disk usage.

### 18.3 Cleanup execution

Cleanup must:
- Be explicit and observable.
- Support dry-run or preview where destructive deletion is involved.
- Report affected data categories.
- Avoid deleting persistent application data during ordinary container cleanup.
- Require explicit operator authorization for destructive resets.

### 18.4 Retention policy decisions

Exact retention durations remain configurable decisions to be finalized before implementation.

## 19. Resource Management

SentinelAI must operate within a documented local resource budget.

### 19.1 Resource categories

Monitor:
- CPU usage.
- Memory usage.
- Disk usage.
- Database connections.
- Container restarts.
- Investigation concurrency.
- Evidence volume.
- Model inference latency.
- GPU memory usage when available.

### 19.2 Resource limits

Deployment configuration should support (aligned with `SPEC-008 v1.1 §14.4` and `SPEC-010 v1.1 §14.1`):
- Container CPU limits.
- Container memory limits.
- Database connection limits.
- Concurrent SSE connections (`10` default).
- Investigation concurrency limits (`4` default).
- Provider query concurrency (`4` default).
- Evidence response limits (`5 MiB` cap).
- Execution timeouts.

### 19.3 Local development considerations

The default configuration must not assume:
- Unlimited RAM.
- Dedicated GPU access.
- A large local model.
- High container concurrency.
- Unlimited observability retention.

The AI Engine must support a separately configured host model provider.

Resource limits must be documented as configurable rather than hardcoded into application behavior.

### 19.4 Resource exhaustion

When resources are exhausted:
- New work may be rejected or queued.
- Existing investigations must fail or pause in a controlled manner.
- Services must report meaningful errors.
- Persistent data must not be corrupted.
- Recovery must not require destructive volume resets.

## 20. Operational Runbooks

The project must maintain concise runbooks for:

1. Initial installation.
2. Starting the core profile.
3. Starting the web profile.
4. Starting the observability profile.
5. Starting the full profile.
6. Configuring a host-side model provider.
7. Configuring an external observability provider.
8. Checking service health.
9. Viewing service logs.
10. Restarting individual services.
11. Gracefully stopping the stack.
12. Running database migrations.
13. Creating a backup.
14. Restoring a backup.
15. Upgrading SentinelAI.
16. Recovering after a host restart.
17. Troubleshooting model connectivity.
18. Troubleshooting observability connectivity.
19. Diagnosing disk exhaustion.
20. Performing a controlled data reset.

Runbooks must clearly distinguish safe operations from destructive operations.

## 21. Repository Structure

Suggested deployment organization:

```text
.
├── compose.yaml
├── Containerfile
├── .env.example
├── frontend/
│   └── Containerfile
├── src/
│   ├── ops/
│   │   ├── backup.py
│   │   └── smoke.py
│   └── persistence/
│       └── migrations.py
├── tests/
│   └── test_spec013_ops.py
└── docs/
    ├── testing-guide.md
    └── reviews/
```

Cross-platform Podman CLI commands (Windows PowerShell and POSIX shells) are preferred over POSIX-only `.sh` scripts.

Backup archives, secret files, generated environment files, and local data must be excluded from Git.

## 22. Operational Security

All operational procedures must comply with SPEC-011.

Requirements:

- Restrict host-exposed ports.
- Do not expose PostgreSQL or internal AI APIs unnecessarily.
- Require authentication for network-accessible deployments.
- Protect backup archives.
- Protect mounted secret files.
- Run containers with least privilege.
- Avoid privileged containers unless explicitly justified.
- Do not mount the host filesystem broadly into application containers.
- Do not expose the Podman socket to application containers.
- Do not expose model or observability credentials through the frontend.
- Use TLS where required by the deployment security model.
- Document the security impact of configuration changes.

## 23. Deployment Verification and Smoke Tests

After initial installation and upgrades, a smoke test must verify:

1. PostgreSQL is ready.
2. Go backend is ready.
3. Python AI Engine is ready.
4. Frontend is accessible when deployed.
5. Go can communicate with Python.
6. Required database schemas exist.
7. Migration versions are compatible.
8. Configured model provider connectivity can be validated.
9. Configured observability providers can be validated.
10. A synthetic incident can be created.
11. An investigation can be started.
12. Investigation progress can be retrieved.
13. An RCA report can be retrieved when execution completes.

Optional providers must be reported as unavailable rather than treated as mandatory deployment failures.

Smoke tests must not modify real production telemetry or execute production remediation.

## 24. Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| OPS-AC-001 | SentinelAI can be deployed using Podman Compose. | `compose.yaml`, `test_spec013_ops.py` |
| OPS-AC-002 | Core, web, observability, full, and external-observability deployment profiles are documented. | `compose.yaml`, `SPEC-013 §5` |
| OPS-AC-003 | Core services can start without the local LGTM stack. | `compose.yaml` (`app` has no LGTM dependency) |
| OPS-AC-004 | First-party containers use reproducible build configurations. | `Containerfile`, `frontend/Containerfile` |
| OPS-AC-005 | Application services run with least necessary privileges. | `USER sentinel`/`node`, `no-new-privileges:true` |
| OPS-AC-006 | Configuration is externalized from container images. | `.env.example`, `src/config.py` |
| OPS-AC-007 | Example configuration files contain no real secrets. | `.env.example`, `test_spec013_ops.py` |
| OPS-AC-008 | Secret provisioning follows SPEC-011. | `AppConfig`, `SecretCipher` |
| OPS-AC-009 | Internal application services are not unnecessarily host-exposed. | `127.0.0.1` bindings in `compose.yaml` |
| OPS-AC-010 | Host-side model provider connectivity is configurable and tested from the AI Engine environment. | `host.containers.internal:host-gateway`, `test_spec013_ops.py` |
| OPS-AC-011 | PostgreSQL and SQLite data persist across container recreation. | `sentinel_data`, `postgres_data`, `test_spec013_ops.py` |
| OPS-AC-012 | LangGraph checkpoints persist outside the AI Engine container filesystem. | `sentinel_data` / `postgres_data` |
| OPS-AC-013 | Startup dependencies use readiness checks rather than relying only on container start order. | `compose.yaml` `service_healthy` |
| OPS-AC-014 | Services support graceful shutdown. | `InvestigationRunner.shutdown()`, `lifespan` |
| OPS-AC-015 | Interrupted investigations remain recoverable after supported restarts. | `recover_interrupted()`, `test_spec013_ops.py` |
| OPS-AC-016 | Liveness and readiness are independently defined. | `/healthz`, `/readyz`, `/api/v1/health` |
| OPS-AC-017 | Database migrations have explicit ownership and execution procedures. | `src/persistence/migrations.py` |
| OPS-AC-018 | Migration failure prevents affected services from reporting readiness. | `migration_ready` check in `/readyz` |
| OPS-AC-019 | A documented backup procedure covers application and AI-owned data. | `src/ops/backup.py` |
| OPS-AC-020 | A documented restore procedure exists and has been tested. | `restore_backup()`, `test_spec013_ops.py` |
| OPS-AC-021 | Backup procedures account for checkpoint and application data consistency. | Atomic SQLite/PG backup + SHA-256 manifest |
| OPS-AC-022 | Application upgrades have documented compatibility checks. | `BackupManifest`, `MigrationStatus` |
| OPS-AC-023 | Rollback procedures distinguish image rollback from database restoration. | `SPEC-013 §16.3` |
| OPS-AC-024 | Structured operational logs include correlation identifiers where applicable. | `CorrelationIdMiddleware`, `test_spec013_ops.py` |
| OPS-AC-025 | Operational logs do not expose secrets. | `redact_text`, `test_spec013_ops.py` |
| OPS-AC-026 | Retention policies cover application, AI, checkpoint, audit, and observability data. | `SPEC-013 §18` |
| OPS-AC-027 | Destructive cleanup operations require explicit operator action. | `SPEC-013 §18.3` |
| OPS-AC-028 | Resource limits and concurrency controls are configurable. | `AppConfig`, `ExecutionLimits`, `compose.yaml` |
| OPS-AC-029 | The project provides installation, backup, restore, upgrade, and troubleshooting runbooks. | `SPEC-013 §20`, `docs/testing-guide.md` |
| OPS-AC-030 | Deployment smoke tests validate critical service interactions. | `src/ops/smoke.py`, `test_spec013_ops.py` |
| OPS-AC-031 | A full local deployment can complete a synthetic investigation. | `run_smoke_suite(mock_model=True)` |
| OPS-AC-032 | Deployment behavior and instructions are validated on the documented development environment. | Podman Compose verification |

## 25. Open Decisions

| ID | Decision | Initial recommendation |
|---|---|---|
| OPS-OD-001 | Compose file organization | One primary Compose file with named profiles |
| OPS-OD-002 | Container image registry | Decide before public release |
| OPS-OD-003 | Image tagging strategy | Semantic application version plus commit identifier |
| OPS-OD-004 | Default exposed ports | Finalize with implementation configuration |
| OPS-OD-005 | Migration execution model | Explicit one-shot migration commands or dedicated migration services |
| OPS-OD-006 | Backup implementation | PostgreSQL logical backup initially |
| OPS-OD-007 | Backup encryption | Align with SPEC-011 and deployment threat model |
| OPS-OD-008 | Default backup retention | Configurable; establish a safe MVP default |
| OPS-OD-009 | Default observability retention | Resource-aware local defaults |
| OPS-OD-010 | Host-side model connectivity | Validate Podman host networking on supported environments |
| OPS-OD-011 | TLS termination | Reverse proxy for network-accessible deployments |
| OPS-OD-012 | Log rotation | Container runtime and application-level policy |
| OPS-OD-013 | Resource defaults | Establish through baseline measurements |
| OPS-OD-014 | Automated upgrade mechanism | Manual documented upgrade initially |
| OPS-OD-015 | Support bundle | Defer automated generation; document diagnostics initially |

These decisions should be resolved through implementation planning or ADRs. They must not silently override existing security or architecture requirements.

## 26. Cross-Specification Dependencies

This specification depends on:

- SPEC-002: Software Requirements Specification.
- SPEC-004: Domain Model and Data Architecture.
- SPEC-005: System Architecture and Service Boundaries.
- SPEC-006: Investigation Workflow and LangGraph Design.
- SPEC-008: API and Event Contracts.
- SPEC-010: Observability Integration Architecture.
- SPEC-011: Security Architecture and Threat Model.
- SPEC-012: Testing Strategy and AI Evaluation Framework.

In particular:

- Database ownership must follow SPEC-005.
- Investigation recovery must follow SPEC-006.
- Health endpoint semantics must follow SPEC-008.
- Provider configuration must follow SPEC-010.
- Secret handling and network security must follow SPEC-011.
- Restore and deployment verification must be validated using SPEC-012.

Any conflict must be recorded for review rather than resolved through undocumented implementation changes.

## 27. Traceability

Every operational requirement must map to:

- Deployment component.
- Configuration or runbook.
- Verification procedure.
- Responsible service.
- Acceptance criterion.
- Relevant specification or ADR.

A deployment feature is not considered complete merely because a Compose configuration exists. It must be exercised and its behavior documented.

## 28. Change Management

Changes to deployment architecture, persistence, backup strategy, migration ownership, networking, or lifecycle behavior require documented review.

Material architecture changes require an ADR.

## 29. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-09 | Initial deployment, operations and lifecycle specification |
| 1.1 | 2026-12-09 | Align with SPEC-005 ADR-001 Python observability ownership, SQLite/PostgreSQL modes, non-root containers, AES-256-GCM restore checks, startup recovery, and /healthz + /readyz probes |