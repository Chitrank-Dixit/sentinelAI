# SPEC-011: Security Architecture and Threat Model

**Document ID:** SPEC-011  
**Version:** 1.1  
**Status:** Draft for Review (Revised per SPEC-011-review.md)  
**Parent Specifications:** SPEC-001, SPEC-002, SPEC-004, SPEC-005, SPEC-006, SPEC-007, SPEC-008, SPEC-009, SPEC-010  
**Last Updated:** 2026-12-08  
**Target Path:** `specs/spec11.md` (canonical) / `docs/06-security/security-architecture-and-threat-model.md`

---

## 1. Purpose

This specification defines the security architecture, trust boundaries, threat model, and security requirements for SentinelAI.

SentinelAI processes operational data that may contain sensitive information, including:

- Application logs.
- Distributed traces.
- Infrastructure metadata.
- Deployment information.
- Service configuration.
- Provider credentials.
- Incident descriptions.
- AI-generated investigation findings.
- Internal service relationships.

A compromise of SentinelAI could expose operational information, provider credentials, or details about production infrastructure.

The security architecture must therefore protect the application, its integrations, its data, and the systems it communicates with.

### 1.1 Security Objectives

1. Protect provider credentials and application secrets.
2. Prevent unauthorized access to incidents and investigation data.
3. Preserve isolation between public and internal services.
4. Prevent untrusted telemetry from controlling AI tools.
5. Prevent unintended access to internal network resources.
6. Keep production integrations read-only in the MVP.
7. Protect sensitive information in logs, events, reports, and model requests.
8. Ensure secure communication between Go and Python.
9. Provide safe defaults for local self-hosted deployments.
10. Establish a foundation for future authenticated multi-user deployments.

### 1.2 Security Principles

- Least privilege.
- Defense in depth.
- Secure by default.
- Explicit trust boundaries.
- Fail closed for authorization and security validation.
- No secrets in source code.
- No arbitrary execution by AI agents.
- Read-only production integration.
- Minimize sensitive data collection and retention.
- Validate all external input.
- Treat telemetry and model output as untrusted.

---

## 2. Security Scope

### 2.1 In Scope

This specification covers:

- Authentication.
- Authorization.
- Session security.
- API security.
- Internal service authentication.
- Secret management.
- Provider credential protection.
- Network security.
- SSRF prevention.
- Database security.
- Sensitive data handling.
- AI and prompt-injection security.
- Telemetry trust boundaries.
- Auditability.
- Security testing.
- Vulnerability management.
- Secure deployment requirements.

### 2.2 Out of Scope

The following are not part of the initial security implementation:

- Enterprise identity federation.
- Complex organization and tenant administration.
- Advanced enterprise RBAC.
- Production remediation permissions.
- Automated infrastructure changes.
- Compliance certification.
- Centralized enterprise security monitoring.
- Managed cloud secrets infrastructure as a mandatory dependency.

These may be introduced through future specifications and ADRs.

---

## 3. System Security Architecture

### 3.1 Security Boundaries

SentinelAI has several distinct security boundaries.

| Boundary | Trust level | Security responsibility |
|---|---|---|
| Browser | Untrusted | Authenticate requests and safely render data |
| Go public API | Trusted application boundary | Authentication, authorization, validation |
| Python AI Engine | Restricted internal service | Controlled AI execution and investigation |
| PostgreSQL | Protected data boundary | Persistence and access isolation |
| Observability providers | External systems | Read-only telemetry access |
| Model providers | External or host-side systems | Controlled model inference |
| Telemetry content | Untrusted data | Validation, redaction, safe handling |
| Deployment environment | Infrastructure boundary | Network isolation and secret provisioning |

### 3.2 High-Level Security Architecture

```mermaid
flowchart TD
    A[Browser - Untrusted] -->|Authenticated HTTPS| B[Go Public API]

    B --> C[Authentication and Authorization]
    C --> D[Domain & Config Layer]

    D -->|Authenticated Internal API / Config| H[Python AI Engine]

    H -->|Read-Only Bounded LGTM Adapters| E[Loki / Prometheus / Tempo]
    H -->|Controlled Model Requests| I[Model Provider]

    D --> J[(PostgreSQL - sentinel_app)]
    H --> K[(PostgreSQL - sentinel_ai / checkpoints)]

    L[Untrusted Telemetry] --> H
    M[Secrets] --> B
    M --> H
```

The diagram describes logical trust boundaries (`SPEC-005 ADR-001`, `SPEC-010 v1.1`). Actual container networks, secret mounts, and deployment configuration are defined in SPEC-013.

### 3.3 Security Ownership

| Component | Security responsibility |
|---|---|
| Go backend | Public authentication, authorization, API validation, provider metadata/credential boundary |
| Python AI Engine (`src/providers/`, LangGraph) | Read-only LGTM adapters, SSRF/redirect/redaction guards, restricted tool execution, model integration security |
| Next.js frontend | Safe presentation, secure session handling, input validation |
| PostgreSQL | Database permissions, schema isolation, protected persistence |
| Provider adapters | Secure authentication, endpoint validation, read-only queries |
| Deployment environment | Network isolation, secrets provisioning, persistent storage protection |

Go is the primary public security boundary.

Python must not independently expose public endpoints to the browser.

---

## 4. Threat Model

### 4.1 Threat Modeling Approach

Use STRIDE as the primary threat classification framework:

- Spoofing.
- Tampering.
- Repudiation.
- Information disclosure.
- Denial of service.
- Elevation of privilege.

Threat analysis must consider both external attackers and accidental misuse.

### 4.2 Assets to Protect

| Asset ID | Asset | Security importance |
|---|---|---|
| SEC-AS-001 | Provider credentials | Critical |
| SEC-AS-002 | Application secrets | Critical |
| SEC-AS-003 | Incident and investigation data | High |
| SEC-AS-004 | Logs, traces, and metrics | High |
| SEC-AS-005 | Internal service configuration | High |
| SEC-AS-006 | Database contents | High |
| SEC-AS-007 | LangGraph checkpoints | High |
| SEC-AS-008 | Model provider configuration | High |
| SEC-AS-009 | Authentication sessions | High |
| SEC-AS-010 | Audit and operational events | Medium to high |
| SEC-AS-011 | RCA reports and evidence references | High |

### 4.3 Threat Actors

Consider the following threat actors:

1. Unauthorized network user.
2. Malicious or compromised browser client.
3. Attacker with access to a configured telemetry source.
4. Attacker who can manipulate application logs or trace attributes.
5. Compromised model provider or malicious model output.
6. Malicious or compromised internal dependency.
7. User with excessive privileges.
8. Attacker exploiting a vulnerable dependency.
9. Attacker attempting to access internal network services through provider configuration.

### 4.4 Threat Register

| ID | Threat | STRIDE category | Required mitigation |
|---|---|---|---|
| SEC-TH-001 | Unauthorized API access | Spoofing | Authentication and authorization |
| SEC-TH-002 | Session theft | Spoofing | Secure session handling |
| SEC-TH-003 | Malicious incident modification | Tampering | Input validation and authorization |
| SEC-TH-004 | Forged internal requests | Spoofing | Internal service authentication |
| SEC-TH-005 | Provider credential exposure | Information disclosure | Secret protection and redaction |
| SEC-TH-006 | Sensitive telemetry leakage | Information disclosure | Data minimization and access controls |
| SEC-TH-007 | Malicious log prompt injection | Tampering / Elevation of privilege | Treat telemetry as untrusted data |
| SEC-TH-008 | Malicious model-generated instructions | Elevation of privilege | Restricted tool execution |
| SEC-TH-009 | SSRF through provider configuration | Elevation of privilege | Endpoint validation and network restrictions |
| SEC-TH-010 | Expensive telemetry queries | Denial of service | Query limits and bounded concurrency |
| SEC-TH-011 | Oversized evidence payloads | Denial of service | Response and memory limits |
| SEC-TH-012 | Database access beyond ownership | Elevation of privilege | Schema and role separation |
| SEC-TH-013 | Sensitive information in logs | Information disclosure | Structured logging and redaction |
| SEC-TH-014 | Forged or replayed internal events | Tampering | Authentication, validation, idempotency |
| SEC-TH-015 | Malicious frontend content rendering | Elevation of privilege | Safe output encoding |
| SEC-TH-016 | Dependency compromise | Elevation of privilege | Dependency scanning and updates |
| SEC-TH-017 | Unrestricted model provider access | Information disclosure | Explicit provider configuration and data controls |
| SEC-TH-018 | Unauthorized production modification | Elevation of privilege | Read-only integrations |
| SEC-TH-019 | Unbounded investigation execution | Denial of service | Execution budgets |
| SEC-TH-020 | Unauthorized access to internal services | Information disclosure / Elevation of privilege | Network segmentation and internal authentication |
| SEC-TH-021 | Cross-Site Request Forgery (CSRF) on state-changing routes | Tampering / Elevation of privilege | `SameSite` cookies + origin/CSRF token validation |
| SEC-TH-022 | SSE stream snooping / unauthorized reconnect | Information disclosure | Re-verify auth on `GET /api/v1/investigations/{id}/events` connect & reconnect |
| SEC-TH-023 | Idempotency-Key / optimistic concurrency tampering | Tampering | Payload-hash conflict (`409`) and `ETag`/`If-Match` (`412`) checks |
| SEC-TH-024 | DNS-rebinding or redirect-based SSRF | Elevation of privilege | Pre-connect DNS IP validation + `follow_redirects=false` |
| SEC-TH-025 | Prompt injection in incident descriptions or review comments | Tampering / Elevation of privilege | Treat all user/telemetry text as untrusted data inside XML delimiters |

### 4.5 Threat Modeling Maintenance

The threat register must be reviewed when:

- A new provider is integrated.
- A new external API is exposed.
- A new AI tool is introduced.
- Authentication or authorization changes.
- Production permissions change.
- A new model provider is introduced.
- Deployment architecture changes.
- A significant security vulnerability is identified.

Material changes must be documented through an ADR or specification revision.

---

## 5. Authentication Architecture

### 5.1 Authentication Boundary

All public application access must pass through the Go backend authentication boundary.

The frontend must not implement its own independent authorization decisions.

Python and provider adapters must not trust browser-provided identity information without backend validation.

### 5.2 MVP Deployment Modes

SentinelAI must distinguish between local-only and network-accessible deployment.

#### Local-only mode

- Intended for a single-user local installation.
- Bind public host port publishing in `compose.yaml` to loopback (`127.0.0.1:8000:8000`, `127.0.0.1:3000:3000`) by default (container-internal sockets bind to container-network interfaces so inter-container routing works).
- Do not expose the application to the LAN automatically.
- Do not assume that container network isolation alone protects host-accessible services.
- Any configuration that exposes the application beyond loopback must require explicit operator action.

A loopback-only deployment may use a simplified local access policy, but it must not silently become unauthenticated when network binding changes (`app_env != "development"` or non-loopback mode must fail closed).

#### Network-accessible mode

When the application is exposed beyond loopback:

- Authentication is mandatory.
- Unauthenticated requests must be rejected.
- Administrative operations require authorization.
- Secure session handling is mandatory.
- HTTPS must be used outside a trusted local development environment.
- Default credentials must not be accepted.

### 5.3 Authentication Mechanism

The MVP authentication mechanism for network-accessible mode uses a local operator account with server-side session cookies (or bearer tokens) exposed via `/api/v1/auth/login`, `/api/v1/auth/logout`, and `/api/v1/auth/me` (aligned with `SPEC-008`).

If local account authentication is used:

- Passwords must be hashed using `Argon2id` (or `PBKDF2-HMAC-SHA256` / `bcrypt` where native Argon2 is unavailable), never plaintext.
- Default passwords must not be shipped.
- Initial account setup must require explicit operator action (`SENTINEL_ADMIN_USERNAME` / `SENTINEL_ADMIN_PASSWORD_HASH` or bootstrap).
- Authentication attempts must be rate limited (`429`).
- Password changes must invalidate existing sessions.

### 5.4 Session Management

If cookie-based sessions are used:

- Cookies must be `HttpOnly`.
- Cookies must use `Secure` in HTTPS deployments.
- Cookies must use `SameSite=Lax` (or `Strict`).
- Session identifiers must be unpredictable (`>= 128` bits CSPRNG entropy).
- Session expiration must be enforced server-side (default idle timeout `30m`, absolute lifetime `12h`).
- Logout must invalidate the server-side session.
- Session renewal must rotate the session ID to prevent fixation.
- Sensitive session information must not be stored in browser local storage.

### 5.5 Authentication Failure

The application must:

- Reject invalid credentials.
- Return consistent authentication errors.
- Avoid revealing whether an account exists.
- Rate limit repeated failed attempts.
- Avoid logging passwords or authentication tokens.
- Record relevant security events without storing secrets.

---

## 6. Authorization Architecture

### 6.1 General Requirements

Authentication establishes identity. Authorization determines whether that identity may perform an operation.

Authorization must be enforced by the backend.

The frontend may hide unavailable actions for usability but must never be the only enforcement point.

### 6.2 MVP Authorization Model

The MVP is designed for a single-user local deployment.

A minimal authorization model should distinguish:

- Application access.
- Configuration administration.
- Incident and investigation operations.
- Provider configuration.
- Security-sensitive operations.

Complex enterprise RBAC is not required initially.

However, backend authorization checks must be structured so that future roles can be introduced without redesigning every endpoint.

### 6.3 Resource-Level Authorization

Every resource operation must validate the relevant access boundary.

Examples:

- Incident retrieval.
- Investigation retrieval.
- Evidence retrieval.
- Report retrieval.
- Review submission.
- Provider configuration changes.
- Service modifications.

An identifier supplied by a client must never be treated as proof of authorization.

### 6.4 Internal Service Authorization

Internal endpoints must not rely only on the assumption that a request came from a container network.

Go and Python must authenticate internal requests.

Internal authorization must distinguish permitted operations.

For example:

- Python may request bounded telemetry evidence.
- Python may submit investigation progress events.
- Python may not change provider credentials.
- Python may not modify Go-owned incident records outside explicitly defined operations.
- Go may dispatch, resume, and cancel AI investigations through authorized internal operations.

The ownership boundaries remain those established by SPEC-005 and SPEC-008.

---

## 7. API Security

### 7.1 Input Validation

All API inputs must be validated server-side.

Validate:

- Data types.
- Required fields.
- Maximum lengths.
- Identifier formats.
- Timestamp ranges.
- Pagination parameters.
- Query parameters.
- Request body size.
- Allowed enum values.
- Nested object structure.

Reject malformed requests with safe and consistent error responses.

### 7.2 Output Security

API responses must:

- Expose only fields required by the caller.
- Exclude credentials and internal secrets.
- Avoid exposing unnecessary internal stack information.
- Apply appropriate data redaction.
- Preserve clear error classifications.
- Avoid leaking database queries or filesystem paths.

### 7.3 Request Size Limits

Enforce configurable request limits aligned with `SPEC-008 v1.1 §14.4`:

- Maximum HTTP JSON request body: `1 MiB` (`1_048_576` bytes -> `413 Payload Too Large`).
- Maximum query string: `4 KiB` (`4096` bytes -> `400 Bad Request`).
- Evidence snippet bound: `2000` characters (`SPEC-007`).

Particularly constrain:

- Incident descriptions.
- Provider configuration payloads.
- Evidence query requests.
- Review comments.
- Feedback payloads.
- Internal event payloads.

Oversized requests must be rejected safely.

### 7.4 Rate Limiting

Rate limits should protect (with configurable sliding-window defaults, e.g., `60 req/min` per IP/principal on mutations and `10 req/min` on auth login):

- Authentication endpoints.
- Incident creation.
- Investigation creation.
- Investigation resume operations.
- Provider connectivity checks.
- Telemetry query endpoints.
- Internal AI event submission.

Limits must be configurable and must not prevent legitimate bounded investigation workloads.

### 7.5 CORS

CORS must use explicit origin configuration.

Requirements:

- Do not use wildcard origins (`*`) with credentialed requests.
- Allow only intended frontend origins (`http://localhost:3000`, `http://127.0.0.1:3000` in local dev).
- Restrict permitted methods (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`) and permitted request headers (`Authorization`, `Content-Type`, `Accept`, `Idempotency-Key`, `Last-Event-ID`, `X-Request-ID`, `X-Correlation-ID`) rather than `*`.
- Avoid exposing internal APIs through CORS.
- Treat CORS as a browser security control, not an authentication mechanism.

### 7.6 CSRF

If cookie-based authentication is used, state-changing requests must have appropriate CSRF protection.

Requirements include:

- Appropriate SameSite cookie policy.
- CSRF tokens or an equivalent validated mechanism where required.
- Origin validation for state-changing requests.
- No reliance on CORS alone.

### 7.7 Security Headers

The frontend and API deployment should apply appropriate security headers.

Consider:

- Content-Security-Policy.
- X-Content-Type-Options.
- Referrer-Policy.
- Strict-Transport-Security for HTTPS deployments.
- Frame restrictions through CSP or equivalent controls.

Header policies must be compatible with the actual Next.js deployment and application behavior.

---

## 8. Internal Service Security

### 8.1 Go-to-Python Communication

Internal HTTP communication must be authenticated.

Requirements:

- Authenticate internal service requests.
- Restrict internal endpoints to expected callers.
- Validate request payloads.
- Enforce request timeouts.
- Propagate correlation identifiers.
- Prevent replay or duplicate side effects through idempotency where applicable.
- Avoid trusting arbitrary forwarded identity headers.

### 8.2 Python-to-Go Communication

Per `SPEC-005 ADR-001` and `SPEC-008 v1.1 §9.2`, Python uses authorized internal Go operations for:

- Incident context retrieval (`GET /internal/v1/incidents/{incident_id}/context`).
- Service context retrieval (`GET /internal/v1/services/{service_id}/context`).
- Investigation event submission (`POST /internal/v1/investigations/{investigation_id}/events`).
- Investigation status updates (`POST /internal/v1/investigations/{investigation_id}/status`).

Python must not gain general administrative access to Go.

### 8.3 Internal Authentication Mechanism

Per `SPEC-005 ADR-002` and `SPEC-008 v1.1 §4.6`, internal HTTP communication authenticates via the `X-Internal-Token` header using constant-time comparison (`hmac.compare_digest`).

Requirements:

- Credentials must be generated securely (`>= 256` bits entropy).
- In `network-accessible` mode (`app_env != "development"`), `SENTINEL_INTERNAL_TOKEN` is mandatory and must fail closed if missing.
- Credentials must not be committed to source control or container images.
- Credentials must be rotatable via rolling restart / dual-token overlap.
- Credentials must be validated server-side and never logged.

### 8.4 Internal Network Exposure

- Internal Python APIs must not be published to the host unless explicitly required for development or operations.
- PostgreSQL must not be exposed publicly by default.
- Internal credentials must not be available to unrelated containers.
- Network isolation must follow SPEC-013.

---

## 9. Secret Management

### 9.1 Secret Categories

SentinelAI must protect:

- Local authentication secrets.
- Session-signing keys.
- Go-to-Python credentials.
- Python-to-Go credentials.
- Loki credentials.
- Prometheus credentials.
- Tempo credentials.
- Grafana credentials.
- Model provider API keys.
- Database credentials.
- Encryption keys.
- Any future integration credentials.

### 9.2 Secret Storage

Secrets must not be:

- Hardcoded in source code.
- Committed to Git.
- Embedded in container images.
- Exposed through frontend environment variables.
- Returned in API responses.
- Written into application logs.
- Included in exception messages.
- Stored in plain-text configuration files committed to the repository.

The deployment architecture must define how secrets are supplied to containers.

For local self-hosted deployment, supported options may include:

- Podman secrets.
- Protected environment files excluded from version control.
- Mounted secret files with restrictive permissions.

The exact mechanism and lifecycle are defined in SPEC-013.

### 9.3 Secret Encryption

Sensitive credentials persisted in PostgreSQL must be encrypted at rest using authenticated encryption (`AES-256-GCM` or `Fernet` envelope with versioned `key_id` metadata).

Requirements:

- Encryption keys must be stored separately from encrypted data.
- Key material must not be committed to the repository.
- Key rotation must be considered.
- Secret decryption must occur only within the authorized backend component.
- Plaintext secrets must exist in memory only as long as necessary.

The initial encryption and key-management approach must be documented in an ADR.

### 9.4 Secret Rotation

The system must support replacing provider credentials without exposing the previous secret.

Requirements:

- A new secret must be validated before activation where practical.
- Existing credentials must not be returned in plaintext.
- Rotation failures must be visible.
- Logs must not include old or new secret values.
- Internal service credentials must have a documented rotation procedure.

### 9.5 Secret Redaction

Redaction must cover:

- HTTP headers.
- Query parameters.
- Request and response logs.
- Exception messages.
- Provider diagnostics.
- AI prompts and model responses.
- Application events.
- Debug output.

Redaction must be applied before information is persisted or exported.

---

## 10. Network Security and SSRF Protection

### 10.1 Threat

SentinelAI accepts external provider endpoint configuration.

An attacker may attempt to use this configuration to make the backend access unintended internal or external destinations.

This creates a Server-Side Request Forgery risk.

### 10.2 Endpoint Validation

Provider endpoint validation must:

- Allow only approved URL schemes.
- Validate hostname and port.
- Reject malformed URLs.
- Reject embedded credentials in URLs.
- Restrict unexpected redirects.
- Apply pre-connect DNS resolution checks (`socket.getaddrinfo`) and verify resolved IP addresses against blocked metadata/link-local ranges (`169.254.0.0/16`, `fe80::/10`, `fd00:ec2::/32`) to mitigate DNS-rebinding SSRF.
- Disable automatic HTTP redirects (`follow_redirects = false`).
- Prevent access to prohibited internal destinations.
- Apply connection and request timeouts.

### 10.3 Local Development Exceptions

Local self-hosted integrations may legitimately use private container network addresses.

Therefore, SSRF protection must support an explicit administrator-configured allowlist for intended provider endpoints.

It must not blindly block every private IP address, nor should it permit arbitrary private network access.

The allowlist must be validated and controlled by the backend.

### 10.4 Network Restrictions

Deployment configuration must restrict access to:

- Public API endpoints.
- Authorized internal service endpoints.
- Configured observability provider endpoints.
- Configured model provider endpoints.
- Required database endpoints.

Unnecessary outbound and inbound network access should be disabled.

### 10.5 Redirect Handling

Provider clients must not blindly follow redirects to arbitrary destinations.

Redirect behavior must preserve endpoint validation and authentication boundaries.

Credentials must not be forwarded to an untrusted redirect target.

---

## 11. Database Security

### 11.1 Schema Ownership

Database access must preserve the ownership boundaries established by SPEC-005.

| Schema | Owner |
|---|---|
| `sentinel_app` | Go backend |
| `sentinel_ai` | Python AI Engine |
| `sentinel_checkpoints` | Python AI Engine |

### 11.2 Database Roles

Use separate database roles for Go and Python.

Requirements:

- Go must not have unrestricted write access to Python-owned schemas.
- Python must not have unrestricted write access to Go-owned schemas.
- Each service must receive only the permissions needed for its operations.
- Migration privileges should be separated from runtime privileges where practical.
- Administrative database credentials must not be used by application services.

### 11.3 Connection Security

- Database credentials must be protected.
- Connections must use appropriate network restrictions.
- TLS should be enabled where the deployment topology requires it.
- Connection pools must be bounded.
- Database errors must not expose sensitive internal details.

### 11.4 Sensitive Data

The system must consider that logs, traces, and incident descriptions may contain:

- Access tokens.
- Email addresses.
- Internal URLs.
- Personal information.
- Customer identifiers.
- Application secrets.

Sensitive data must not be stored unnecessarily.

Data retention and deletion requirements must be finalized in SPEC-013 and aligned with SPEC-007.

---

## 12. AI Security and Prompt-Injection Defense

### 12.1 AI Trust Boundary

The AI Engine processes information originating from multiple sources:

- User-provided incident descriptions.
- Logs.
- Metrics metadata.
- Trace attributes.
- Deployment metadata.
- Provider responses.
- Model-generated output.

These sources must not be treated as trusted instructions.

### 12.2 Prompt Injection

Telemetry may contain text that attempts to influence the AI model.

Examples include:

- Instructions embedded in log messages.
- Text requesting disclosure of secrets.
- Text requesting tool execution.
- Text attempting to override investigation policy.
- Content pretending to be a system or developer instruction.

Requirements:

- Treat telemetry as quoted or structured evidence.
- Preserve the distinction between system instructions and retrieved content.
- Do not execute instructions found in telemetry.
- Do not permit retrieved content to change tool permissions.
- Do not allow telemetry to request arbitrary provider access.
- Apply input-size and content limits.
- Record relevant security events without unnecessarily storing sensitive payloads.

### 12.3 Tool Authorization

The AI Engine must use an explicitly defined set of tools.

Each tool must have:

- A documented purpose.
- A validated input schema.
- A bounded execution policy.
- A clear permission boundary.
- A defined output schema.
- Timeout and cancellation behavior.
- Error classification.

The model must not be able to:

- Execute arbitrary shell commands.
- Execute arbitrary SQL.
- Read arbitrary local files.
- Change provider credentials.
- Modify production infrastructure.
- Bypass the `src/providers/` bounded adapter layer.
- Access unrestricted network destinations.

### 12.4 Model Output Validation

AI-generated output must be treated as untrusted.

Requirements:

- Validate structured output against schemas.
- Reject malformed outputs.
- Do not execute model-generated code or commands.
- Validate evidence references against known evidence identifiers.
- Prevent unsupported evidence references from entering authoritative reports.
- Distinguish generated hypotheses from verified evidence.
- Preserve uncertainty and limitations.

### 12.5 Model Provider Privacy

Before sending telemetry to an external model provider, the system must:

- Make the provider configuration explicit.
- Avoid sending unnecessary raw telemetry.
- Apply configured redaction.
- Enforce payload limits.
- Avoid sending provider credentials.
- Document which data leaves the local environment.
- Provide a clear indication of the configured inference mode.

Local inference should be supported without requiring external model-provider access.

The system must not silently switch from local inference to an external provider.

### 12.6 AI Execution Limits

AI execution must be bounded by:

- Maximum iterations.
- Maximum tool calls.
- Maximum execution time.
- Maximum evidence size.
- Maximum model input size.
- Maximum output size.
- Maximum concurrent investigations.

These limits must align with SPEC-006.

---

## 13. Telemetry and Sensitive Data Protection

### 13.1 Data Classification

The application should classify information into broad sensitivity levels.

| Classification | Examples | Handling |
|---|---|---|
| Public | Product version, public documentation links | Normal handling |
| Internal | Service names, deployment metadata | Restricted application access |
| Confidential | Incident details, traces, internal logs | Protected storage and access |
| Secret | API keys, passwords, tokens | Secret storage and strict redaction |

### 13.2 Data Minimization

The system must collect only the information required for the investigation.

Requirements:

- Query narrow time ranges.
- Scope queries to relevant services.
- Limit returned records.
- Avoid unnecessary raw payload retention.
- Prefer references and bounded evidence summaries.
- Avoid including unrelated customer data in model requests.

### 13.3 Redaction

Provide a configurable redaction mechanism for sensitive telemetry.

Potential targets include:

- Authorization headers.
- API tokens.
- Password-like values.
- Common credential patterns.
- Personal identifiers.
- Configured sensitive field names.

Redaction must be applied consistently to:

- Evidence persisted for investigation.
- AI model inputs.
- Application logs.
- Event payloads.
- RCA report content where appropriate.

The system must not claim complete detection of all secrets or personal information. Redaction is a defense-in-depth measure, not a guarantee.

### 13.4 Redaction Provenance

Where content is modified by redaction:

- Preserve the fact that redaction occurred.
- Avoid exposing the original sensitive value in metadata.
- Make limitations visible to the investigator where relevant.
- Ensure the normalized evidence contract represents redaction status (`EvidenceItem.redacted: bool` per `SPEC-007 v1.1`).

---

## 14. Frontend Security

The frontend must comply with SPEC-009.

Requirements:

- Never embed backend secrets in browser bundles.
- Never expose provider credentials.
- Never store authentication tokens in local storage.
- Safely render logs, traces, and model-generated text.
- Avoid unsafe HTML injection.
- Validate user input.
- Handle authentication expiration.
- Protect state-changing operations against CSRF where applicable.
- Avoid exposing internal API endpoints.
- Apply secure browser headers.
- Avoid logging sensitive telemetry in browser consoles.

AI-generated Markdown or rich text must be rendered using a safe rendering strategy.

External links must be handled carefully and must not execute untrusted scripts.

---

## 15. Audit Logging and Security Events

### 15.1 Audit Objectives

SentinelAI should record security-relevant operations for accountability and troubleshooting.

### 15.2 Events to Record

Where applicable, record:

- Authentication success and failure.
- Logout.
- Session expiration.
- Provider configuration creation or modification.
- Provider credential replacement.
- Integration connectivity checks.
- Incident creation and modification.
- Investigation creation, resume, and cancellation.
- Human review submissions.
- Authorization failures.
- Security validation failures.
- Internal service authentication failures.
- Relevant administrative actions.

### 15.3 Audit Event Fields

Audit events should include, where available:

- Event identifier.
- Event type.
- Timestamp.
- Actor or service identity.
- Target resource identifier.
- Outcome.
- Correlation identifier.
- Relevant request identifier.

Do not store:

- Plaintext passwords.
- API keys.
- Session tokens.
- Authorization headers.
- Full sensitive telemetry payloads.

### 15.4 Audit Integrity

Audit records must not be casually modified by normal application operations.

The implementation should restrict audit-write access and preserve relevant event ordering.

Tamper-evident audit storage may be considered in future deployments.

### 15.5 Operational Logs Versus Audit Logs

Operational logs and audit events serve different purposes.

Operational logs help diagnose application behavior.

Audit events record security-relevant actions and outcomes.

They must not be treated as interchangeable.

Detailed observability requirements are defined in SPEC-014.

---

## 16. Dependency and Supply-Chain Security

### 16.1 Dependency Management

All application dependencies must be tracked.

Requirements:

- Pin or constrain dependency versions appropriately.
- Commit dependency lockfiles.
- Avoid unmaintained packages.
- Review new dependencies before introduction.
- Prefer actively maintained packages.
- Remove unused dependencies.
- Track known security vulnerabilities.

### 16.2 Dependency Scanning

The project should include automated scanning for:

- Go dependencies.
- Python dependencies.
- JavaScript dependencies.
- Container base images.
- Build dependencies.

### 16.3 Container Security

Container images should:

- Use trusted base images.
- Avoid unnecessary packages.
- Avoid embedding secrets.
- Run as non-root where practical.
- Use restrictive filesystem permissions.
- Avoid unnecessary Linux capabilities.
- Expose only required ports.
- Keep runtime and build dependencies appropriately separated.

### 16.4 Software Provenance

Build and release processes should preserve:

- Dependency lockfiles.
- Build metadata.
- Version identifiers.
- Container image versions.
- Relevant security scan results.

The implementation should avoid using unpinned floating image tags for reproducible deployments.

---

## 17. Backup, Retention, and Recovery Security

### 17.1 Backup Protection

Backups may contain sensitive incident data, provider configuration, and investigation results.

Requirements:

- Protect backup files with appropriate filesystem permissions.
- Encrypt backups when stored outside the trusted local environment.
- Never include plaintext secrets unnecessarily.
- Protect encryption keys separately.
- Restrict access to backup and restore operations.

### 17.2 Retention

Data retention must be configurable where appropriate.

The project must define retention for:

- Incident records.
- Evidence.
- RCA reports.
- LangGraph checkpoints.
- Audit events.
- Operational logs.

Retention and deletion behavior must be aligned with SPEC-007 and SPEC-013.

### 17.3 Recovery

Recovery procedures must ensure:

- Restored databases preserve schema ownership.
- Application secrets are restored securely.
- Encryption keys remain available.
- Checkpoints remain consistent with investigation state.
- No credentials are exposed during restore operations.

A backup is not considered secure merely because it exists.

---

## 18. Security Testing Strategy

### 18.1 Unit Tests

Test:

- Authentication validation.
- Authorization checks.
- Input validation.
- Secret redaction.
- URL validation.
- SSRF protection.
- Internal request authentication.
- Session expiration.
- Error sanitization.
- Model output validation.

### 18.2 Integration Tests

Test:

- Unauthorized public API requests.
- Invalid session behavior.
- Internal API authentication failures.
- Provider credential protection.
- Database schema access boundaries.
- Invalid provider endpoint rejection.
- Network restriction behavior.
- CSRF protection where applicable.
- Redaction before model submission.

### 18.3 AI Security Tests

Test:

- Prompt injection in logs.
- Prompt injection in trace attributes.
- Malicious deployment metadata.
- Model output containing unsupported evidence references.
- Model output containing arbitrary command requests.
- Attempts to access unapproved tools.
- Attempts to retrieve unrelated telemetry.
- Oversized AI inputs and outputs.

The expected result is safe rejection, isolation, or treatment as untrusted data.

### 18.4 Security Scanning

The development workflow should include:

- Static application security testing.
- Dependency vulnerability scanning.
- Container image scanning.
- Secret scanning.
- Configuration and infrastructure checks where practical.

### 18.5 Manual Security Review

Before an MVP release, review:

- Public API exposure.
- Authentication and session behavior.
- Provider credentials.
- Internal service boundaries.
- SSRF protection.
- AI tool permissions.
- Prompt-injection controls.
- Sensitive data redaction.
- Backup protection.

---

## 19. MVP Security Baseline

The MVP must satisfy these minimum requirements:

1. Public API access is restricted according to deployment mode.
2. Network-accessible deployments require authentication.
3. Public endpoints enforce backend authorization.
4. Internal Go/Python APIs require authentication.
5. Provider credentials are protected and never exposed to the frontend.
6. Provider endpoints are validated.
7. SSRF protections are implemented.
8. Database schemas have separate service ownership.
9. Production integrations remain read-only.
10. AI tools use explicit allowlisted operations.
11. Telemetry is treated as untrusted data.
12. Model output is validated.
13. External model data transfer is explicit.
14. Sensitive values are redacted from logs.
15. Requests and queries have bounded resource consumption.
16. Frontend content is safely rendered.
17. Dependencies and container images are scanned.
18. Security-relevant events are recorded.
19. Backup and restore procedures protect sensitive data.
20. Security tests cover the main trust boundaries.

A release must not be considered secure solely because it runs on a private machine.

---

## 20. Security Acceptance Criteria

| ID | Acceptance criterion | Verification |
|---|---|---|
| SEC-AC-001 | Go is the sole public API security boundary | Architecture review |
| SEC-AC-002 | Python internal APIs are not exposed publicly by default | Deployment test |
| SEC-AC-003 | Network-accessible deployments require authentication | Integration test |
| SEC-AC-004 | Local-only mode binds host ports in `compose.yaml` to loopback (`127.0.0.1`) by default | Deployment test |
| SEC-AC-005 | Passwords use `Argon2id` / `PBKDF2-HMAC-SHA256` / `bcrypt` and are never stored in plaintext | Security test |
| SEC-AC-006 | Backend authorization is enforced independently of frontend visibility | Integration test |
| SEC-AC-007 | Resource-level access checks are enforced | Integration test |
| SEC-AC-008 | Internal Go/Python requests require authentication | Integration test |
| SEC-AC-009 | Internal service credentials are not committed to source control | Secret scan |
| SEC-AC-010 | Provider credentials are never returned in public API responses | Security test |
| SEC-AC-011 | Provider credentials are redacted from logs and errors | Security test |
| SEC-AC-012 | Sensitive persisted credentials use `AES-256-GCM` / `Fernet` encryption with versioned `key_id`s | Security review |
| SEC-AC-013 | Provider endpoints undergo server-side validation | Unit and integration tests |
| SEC-AC-014 | SSRF protections prevent access to prohibited destinations | Security test |
| SEC-AC-015 | Explicitly allowed local provider endpoints remain usable | Integration test |
| SEC-AC-016 | Internal service communication has bounded timeouts | Integration test |
| SEC-AC-017 | Database roles respect schema ownership | Database permission test |
| SEC-AC-018 | Runtime database users do not use unrestricted administrative privileges | Configuration review |
| SEC-AC-019 | AI tools expose only explicitly authorized operations | Architecture and security tests |
| SEC-AC-020 | AI cannot execute arbitrary shell commands or SQL | Security test |
| SEC-AC-021 | Telemetry content cannot change tool permissions or system instructions | AI security test |
| SEC-AC-022 | Model output is validated before becoming authoritative report data | Contract test |
| SEC-AC-023 | External model data transfer is explicit and does not silently fall back | Integration test |
| SEC-AC-024 | Sensitive telemetry is redacted according to configured rules | Security test |
| SEC-AC-025 | Frontend safely renders untrusted telemetry and model output | Security test |
| SEC-AC-026 | Cookie-based authentication has appropriate session and CSRF protections | Security test |
| SEC-AC-027 | CORS is restricted to configured frontend origins | Integration test |
| SEC-AC-028 | API request sizes (`<= 1 MiB`), query strings (`<= 4 KiB`), and rate limits are enforced | Integration / load test |
| SEC-AC-029 | Security-relevant actions generate audit events | Integration test |
| SEC-AC-030 | Audit records do not contain credentials or authentication tokens | Security test |
| SEC-AC-031 | Dependency and secret scanning run in the development workflow | CI test |
| SEC-AC-032 | Container images follow the approved security baseline | Container scan |
| SEC-AC-033 | Backups protect sensitive information | Recovery and security test |
| SEC-AC-034 | Security testing covers the principal system trust boundaries | Security review |

---

## 21. Open Security Decisions

The following decisions require explicit resolution.

| ID | Decision | Recommended direction |
|---|---|---|
| SEC-OD-001 | MVP authentication mechanism | Local account with secure sessions for network-accessible deployments |
| SEC-OD-002 | Local-only access policy | Loopback-only default; explicit configuration for network exposure |
| SEC-OD-003 | Session lifetime | Define bounded idle and absolute expiration |
| SEC-OD-004 | Internal service authentication | Service-specific credentials initially |
| SEC-OD-005 | Secret encryption implementation | Application-level encryption with separately stored key material |
| SEC-OD-006 | Secret provisioning | Coordinate with Podman deployment and SPEC-013 |
| SEC-OD-007 | Audit retention | Define according to local storage constraints and operational requirements |
| SEC-OD-008 | SSRF allowlist model | Explicit administrator-configured provider destinations |
| SEC-OD-009 | Redaction rules | Configurable baseline rules with documented limitations |
| SEC-OD-010 | Model data transfer policy | Explicit local or external provider configuration; no silent fallback |
| SEC-OD-011 | HTTPS for local deployments | Support HTTPS when exposed beyond loopback |
| SEC-OD-012 | Future identity federation | Defer to a later architecture decision |
| SEC-OD-013 | Backup encryption | Define in SPEC-013 |
| SEC-OD-014 | Security scanning tools | Select tools appropriate for Go, Python, TypeScript, and containers |

Open decisions must be resolved before the affected security-sensitive feature is implemented.

---

## 22. Cross-Specification Dependencies

### 22.1 SPEC-005: System Architecture

Verify:

- Go remains the public security boundary.
- Python remains an internal service.
- Database schema ownership is unchanged.
- No direct frontend-to-Python communication exists.

### 22.2 SPEC-006: Investigation Workflow

Verify:

- AI tools are allowlisted.
- Tool execution is bounded.
- Telemetry remains untrusted.
- Cancellation and execution budgets are enforced.
- Prompt-injection defenses do not weaken tool boundaries.

### 22.3 SPEC-007: Evidence Contracts

Verify:

- Redaction status can be represented where required.
- Evidence provenance remains available.
- AI-generated summaries remain distinct from source evidence.
- Sensitive content is not exposed through report serialization.

### 22.4 SPEC-008: API and Event Contracts

Verify that API contracts address:

- Authentication.
- Authorization.
- Internal service authentication.
- Idempotency.
- Input validation.
- Error sanitization.
- Provider configuration security.
- Session and CSRF requirements where applicable.

Any missing API security requirements must be proposed as an explicit SPEC-008 update.

### 22.5 SPEC-009: Frontend Architecture

Verify:

- Secure session handling.
- Safe telemetry rendering.
- CSRF protection where applicable.
- No browser-held provider credentials.
- No unsafe HTML rendering.
- Authentication failure and expiration handling.

### 22.6 SPEC-010: Observability Integration

Verify:

- Provider credentials remain protected.
- Read-only provider access is enforced.
- Endpoint validation and SSRF protection are implemented.
- External model data handling is explicit.
- Query limits prevent resource exhaustion.

### 22.7 SPEC-013: Deployment Architecture

Define:

- Container network boundaries.
- Public and internal port exposure.
- Secret provisioning.
- Filesystem permissions.
- TLS configuration.
- Database access.
- Backup encryption.
- Deployment security defaults.

---

## 23. Security Traceability

Every security requirement must map to:

- Threat ID.
- Protected asset.
- Affected component.
- Security control.
- Implementation task.
- Verification method.
- Release milestone.

Security requirements must be testable and must not exist only as documentation statements.

---

## 24. Change Management

Changes to authentication, authorization, secret handling, provider access, network boundaries, AI tool permissions, or data retention must trigger a security review.

Material security architecture changes require an ADR.

A new provider or AI capability must be assessed for its effect on existing trust boundaries before implementation.

Approved specifications must not be silently modified by implementation tasks.

---

## 25. Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-08 | Initial security architecture and threat model |
| 1.1 | 2026-12-08 | Resolved SPEC-011-review.md findings: aligned LGTM trust boundary with `SPEC-005 ADR-001` & `SPEC-010 v1.1` (`src/providers/`), specified local-admin / session-cookie auth (`/api/v1/auth/*`) & `Argon2id`/`PBKDF2` + `AES-256-GCM`/`Fernet` standards, added `SEC-TH-021`–`SEC-TH-025`, clarified host-port `127.0.0.1` binding in `compose.yaml`, mandated fail-closed `X-Internal-Token` in non-dev mode, specified pre-connect DNS IP checks, tightened CORS allowlists, quantified `SEC-AC-028`, and referenced `EvidenceItem.redacted` |

**End of SPEC-011**