# SPEC-001: SentinelAI — Product Vision and Scope

| Attribute | Value |
|---|---|
| Document ID | SPEC-001 |
| Document Name | Product Vision and Scope |
| Project | SentinelAI |
| Version | 1.1 |
| Status | Draft |
| Classification | Foundational Product Specification |
| Owner | SentinelAI Project |
| Last Updated | 2026-12-06 |

---

# 1. Executive Summary

SentinelAI is a self-hosted, AI-powered Site Reliability Engineering (SRE) copilot designed to assist engineers in investigating software incidents and identifying their likely root causes.

Modern software systems generate large volumes of observability data, including application logs, metrics, distributed traces, deployment events, and infrastructure telemetry.

Although observability platforms make this data accessible, engineers still need to manually correlate information across multiple sources to understand complex production incidents.

SentinelAI addresses this challenge by introducing an AI-powered investigation layer on top of existing observability platforms.

It collects relevant evidence, coordinates specialized investigation workflows, generates and evaluates root-cause hypotheses, and produces structured reports that engineers can inspect and review.

SentinelAI does not replace existing observability platforms. It complements them by transforming telemetry into actionable, explainable investigation results.

The initial release will focus on a self-hosted environment using the Grafana LGTM ecosystem, a Go application backend, a Python-based AI engine, and a Next.js frontend.

# 2. Product Vision

## 2.1 Vision Statement

Build an extensible, self-hosted AI SRE copilot that helps engineering teams understand production incidents through automated evidence collection, intelligent investigation, and explainable root cause analysis.

## 2.2 Mission

Reduce the time and effort required to investigate software incidents by automating repetitive evidence-gathering and correlation tasks while keeping engineers in control of conclusions and operational decisions.

## 2.3 Core Value Proposition

SentinelAI converts fragmented observability signals into structured, evidence-backed incident investigations.

Instead of manually navigating multiple observability dashboards, engineers should be able to initiate an investigation and receive:

- A clear incident summary.
- An understanding of affected services.
- A correlated timeline of relevant events.
- Supporting and contradicting evidence.
- Ranked root-cause hypotheses.
- An explanation of uncertainty and missing information.
- Recommended next investigative steps.

# 3. Problem Statement

## 3.1 Current Challenges

Investigating production incidents frequently requires engineers to:

1. Identify the affected application or service.
2. Locate relevant logs across multiple systems.
3. Examine metrics around the incident window.
4. Inspect distributed traces to identify problematic dependencies.
5. Correlate deployment and configuration changes.
6. Develop potential explanations.
7. Validate explanations against additional evidence.
8. Document findings and remediation recommendations.

These activities are often performed manually and repeatedly.

## 3.2 Problems SentinelAI Addresses

**Fragmented evidence**

Relevant information is distributed across logs, metrics, traces, deployment systems, and infrastructure monitoring tools.

**Manual correlation**

Engineers must independently establish relationships between symptoms, dependencies, and recent changes.

**Investigation overhead**

Significant engineering time is spent gathering information before meaningful root-cause analysis begins.

**Knowledge dependency**

Incident investigation often depends heavily on the experience of individual engineers who understand the system.

**Inconsistent incident documentation**

Investigation quality and report structure can vary significantly between incidents and engineering teams.

## 3.3 Desired Outcome

SentinelAI should reduce repetitive investigation work and improve the quality, consistency, and traceability of incident analysis.

It must not claim that every incident can be diagnosed automatically.

When evidence is insufficient, SentinelAI should explicitly report uncertainty and explain what additional information is required.

# 4. Product Goals

## 4.1 Primary Goals

| ID | Goal | Description |
|---|---|---|
| PG-001 | Automated investigation | Automate evidence gathering across observability systems. |
| PG-002 | Evidence correlation | Connect relevant logs, metrics, traces, and deployment events. |
| PG-003 | Root cause analysis | Generate plausible root-cause hypotheses supported by evidence. |
| PG-004 | Explainability | Make investigation conclusions traceable to their evidence. |
| PG-005 | Human oversight | Allow engineers to review, challenge, and approve investigation outcomes. |
| PG-006 | Durability | Preserve investigation state and support execution recovery. |
| PG-007 | Extensibility | Support additional observability providers and model backends. |
| PG-008 | Self-hosting | Allow deployment within infrastructure controlled by the user. |
| PG-009 | Evaluation | Measure investigation quality against reproducible test scenarios. |

## 4.2 Secondary Goals

- Provide a unified incident investigation interface.
- Maintain an auditable investigation history.
- Support multiple investigations and affected services.
- Make AI model selection configurable.
- Provide operational visibility into SentinelAI itself.
- Enable future integration with development and deployment platforms.

# 5. Target Users and Personas

## 5.1 SRE Engineer

**Primary objective:** Identify and resolve production incidents efficiently.

Needs:
- Correlated observability evidence.
- Service dependency context.
- Incident timelines.
- Root-cause hypotheses.
- Evidence-backed recommendations.

## 5.2 Backend Engineer

**Primary objective:** Understand failures in application services.

Needs:
- Relevant application logs.
- Slow or failing distributed traces.
- Dependency failures.
- Deployment correlations.
- Technical explanations of application behavior.

## 5.3 Platform Engineer

**Primary objective:** Understand infrastructure and platform-related incidents.

Needs:
- Metrics and resource trends.
- Service health information.
- Infrastructure-related signals.
- Cross-service dependency analysis.

## 5.4 Engineering Lead

**Primary objective:** Understand incident outcomes and improve engineering reliability.

Needs:
- Consistent RCA reports.
- Incident history.
- Investigation quality.
- Recurring failure patterns.
- Review and audit capabilities.

# 6. Product Principles

The following principles govern product design and implementation.

## 6.1 Evidence Before Conclusions

Every important root-cause conclusion must be associated with identifiable evidence.

SentinelAI must distinguish:

- Directly observed facts.
- AI-generated hypotheses.
- Inferences derived from multiple observations.
- Recommendations requiring human judgment.

## 6.2 Explainability Over Artificial Certainty

The system must not present unsupported conclusions as established facts.

It must communicate:
- Why a hypothesis was generated.
- Which evidence supports it.
- Which evidence contradicts it.
- What information remains missing.
- How confident the system is and why.

## 6.3 Human Control

Engineers remain responsible for operational decisions.

The initial release is read-only with respect to monitored production systems.

No autonomous production remediation is permitted in the MVP.

## 6.4 Observability Platform Independence

SentinelAI must not depend conceptually on a single observability vendor.

Provider-specific implementations should be replaceable behind stable integration boundaries.

## 6.5 Model Independence

SentinelAI must support configurable model providers.

The product should not require a specific commercial LLM or cloud AI service.

## 6.6 Self-Hosted First

Users should be able to run SentinelAI in an environment they control.

External model services may be supported as optional integrations, but must not be mandatory.

## 6.7 Controlled AI Execution

AI investigations must operate within defined execution limits.

These include:
- Maximum execution duration.
- Maximum investigation iterations.
- Maximum tool calls.
- Maximum evidence volume.
- Provider-specific query limits.
- Cancellation and recovery behavior.

# 7. Product Scope

## 7.1 MVP Scope

The initial release must provide the following capabilities.

### Incident Management

- Create incidents manually.
- View and update incidents.
- Associate incidents with affected services.
- Define incident severity and time windows.
- Initiate investigations.

### Observability Integration

- Connect to Grafana LGTM.
- Retrieve logs through Loki.
- Retrieve metrics through Prometheus.
- Retrieve traces through Tempo.
- Normalize provider results into a common evidence representation.
- Handle provider failures independently.

### AI Investigation

- Classify incidents.
- Create investigation plans.
- Execute specialized evidence investigations.
- Aggregate evidence.
- Generate root-cause hypotheses.
- Evaluate supporting and contradicting evidence.
- Identify missing evidence.
- Repeat investigation within defined limits.
- Generate structured RCA reports.

### Investigation Lifecycle

- Track investigation status.
- Stream progress to the frontend.
- Persist execution state.
- Resume interrupted investigations.
- Cancel running investigations.
- Record failures and tool executions.

### Human Review

- View generated RCA reports.
- Inspect evidence references.
- Submit review feedback.
- Request additional investigation.
- Accept or reject investigation conclusions.

### User Interface

- Dashboard.
- Incident management.
- Investigation workspace.
- Investigation timeline.
- Evidence explorer.
- Hypothesis viewer.
- RCA report viewer.
- Integration configuration.

### Quality and Evaluation

- Synthetic incident environment.
- Reproducible incident scenarios.
- Ground-truth root-cause definitions.
- Automated AI evaluation.
- Regression testing.

## 7.2 Explicitly Out of Scope for MVP

The following capabilities must not be implemented as mandatory MVP requirements:

- Replacing Grafana or other observability platforms.
- Building proprietary metrics, logs, or trace storage engines.
- Autonomous production remediation.
- Arbitrary shell command execution.
- Arbitrary SQL execution by AI agents.
- Kubernetes orchestration.
- Multi-region distributed deployment.
- Enterprise multi-tenancy.
- Kafka-based event infrastructure.
- Neo4j-based graph storage.
- Mandatory vector database infrastructure.
- Automated incident creation from every alert source.
- Advanced predictive incident prevention.

These capabilities may be considered in future releases.

# 8. Future Product Direction

The architecture should allow future expansion without requiring these capabilities in the MVP.

## 8.1 Additional Integrations

- SigNoz.
- Additional OpenTelemetry-compatible observability providers.
- GitHub deployment and commit history.
- Alert management platforms.
- Incident communication platforms.

## 8.2 Advanced Investigation

- Kubernetes workload and cluster investigation.
- Historical incident comparison.
- Recurring failure detection.
- Cross-incident knowledge retrieval.
- Dependency graph analysis.
- More advanced anomaly detection.

## 8.3 Collaboration

- Multi-user access.
- Team-level investigation ownership.
- Role-based permissions.
- Shared incident reports.
- Collaboration and review workflows.

## 8.4 Controlled Remediation

Future versions may support approved operational actions.

Any remediation capability must include:
- Explicit authorization.
- Human approval.
- Restricted action catalogs.
- Execution audit trails.
- Verification after execution.
- Rollback or recovery planning where applicable.

# 9. Product Success Metrics

Success must be evaluated through measurable outcomes rather than the presence of AI features.

| Metric | Description |
|---|---|
| Root-cause accuracy | Percentage of test incidents where the correct root cause is identified. |
| Evidence precision | Proportion of retrieved evidence that is relevant to the investigation. |
| Evidence recall | Proportion of relevant ground-truth evidence successfully identified. |
| Unsupported claim rate | Percentage of factual report claims lacking adequate evidence. |
| Investigation completion rate | Percentage of investigations reaching a valid terminal outcome. |
| Investigation latency | Time from investigation initiation to final report. |
| Recovery success rate | Percentage of interrupted investigations successfully resumed. |
| Provider reliability | Successful retrieval rate across configured observability integrations. |
| Human acceptance rate | Percentage of reports accepted by reviewers without substantial correction. |

Numerical targets will be defined in a separate performance and AI evaluation specification after establishing a reproducible baseline.

# 10. Product Constraints and Assumptions

## 10.1 Deployment Constraints

- Local development must support Podman Compose.
- Core application services must be independently startable.
- Infrastructure profiles must allow selective startup.
- Persistent application data must use named volumes.
- The application must not require Kubernetes for local operation.

## 10.2 Technology Direction

The initial technology direction is:

| Layer | Technology |
|---|---|
| Frontend | Next.js and TypeScript |
| Application backend | Go |
| AI engine | Python and FastAPI |
| AI orchestration | LangChain and LangGraph |
| Database | PostgreSQL |
| Observability | Grafana, Prometheus, Loki, Tempo |
| Telemetry collection | OpenTelemetry |
| Deployment | Podman Compose |
| API contracts | OpenAPI and JSON Schema |

Detailed versions, libraries, architectural choices, and service contracts will be established in subsequent specifications and ADRs.

## 10.3 Resource Constraints

The development environment may have limited memory and compute resources.

Therefore:
- Heavy infrastructure must be optional during normal application development.
- Local inference must be configurable.
- The architecture must avoid unnecessary infrastructure dependencies.
- Resource usage must be measured before recommending full-stack execution.

## 10.4 Data Assumptions

- Telemetry data may contain sensitive information.
- External telemetry must be treated as untrusted input.
- Evidence must retain source provenance.
- Large telemetry payloads should not be copied indiscriminately into AI state.
- Data retention and redaction policies will be defined separately.

# 11. Product-Level Acceptance Criteria

SPEC-001 is considered satisfied when the project has a clear and approved product direction.

The following conditions must hold:

- [ ] Product vision and mission are clearly defined.
- [ ] Target users and their needs are documented.
- [ ] Primary product goals are identifiable and measurable.
- [ ] MVP scope is explicitly defined.
- [ ] Non-goals and exclusions are documented.
- [ ] Future capabilities are separated from MVP requirements.
- [ ] Product principles establish evidence, explainability, and human control.
- [ ] Success metrics are defined.
- [ ] Technology direction is documented without prematurely freezing implementation details.
- [ ] All unresolved product-level decisions are recorded.

# 12. Dependencies on Subsequent Specifications

This document establishes product direction but does not define detailed implementation behavior.

The canonical subsequent specification index is maintained in `SPEC-002 §22` (`SPEC-004` through `SPEC-020`). The initial summary table below is superseded by `SPEC-002 §22` where numbering differs:

| Specification | Responsibility |
|---|---|
| SPEC-002: Software Requirements Specification | Detailed functional and non-functional requirements |
| SPEC-003: Use Cases and User Journeys | Detailed user and system workflows |
| SPEC-004: System Architecture | Complete component architecture |
| SPEC-005: Architecture Decision Records | Formal technical decisions |
| SPEC-006: Service Boundaries | Go, Python, and frontend responsibilities |
| SPEC-007: Data Architecture | Domain models and persistence |
| SPEC-008: API Contracts | Public and internal APIs |
| SPEC-009: AI Investigation Design | LangGraph workflow and agents |
| SPEC-010: Observability Integration | Provider-specific retrieval behavior |
| SPEC-011: Frontend Specification | UX and screen-level behavior |
| SPEC-012: Infrastructure Specification | Podman and deployment design |
| SPEC-013: Security Specification | Threat model and security requirements |
| SPEC-014: Quality Specification | Testing and evaluation |
| SPEC-015: Implementation Roadmap | Milestones and acceptance criteria |

Additional specifications will be created as necessary.

# 13. Change Management

Changes to product scope must be documented.

A change that affects MVP boundaries, product goals, or core principles requires review of this specification and any dependent specifications.

Future capabilities must not silently become MVP requirements.

Each approved revision must update the document version and change history.

## Change History

| Version | Date | Description |
|---|---|---|
| 1.0 | 2026-12-05 | Initial product vision and scope draft |
| 1.1 | 2026-12-06 | Noted canonical SPEC-004–SPEC-020 index in SPEC-002 §22 |

---

**End of SPEC-001**