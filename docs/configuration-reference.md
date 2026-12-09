# SentinelAI Configuration Reference (`SPEC-015`)

All Python settings are loaded by `AppConfig` (`src/config.py`) using the `SENTINEL_` prefix and `__` nested delimiter. Secret values may also be provided via `<ENV_KEY>_FILE` (e.g., `SENTINEL_INTERNAL_TOKEN_FILE=/run/secrets/internal_token`), and ambiguous dual configuration raises a startup `ValueError`.

## 1. Application & Environment

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `SENTINEL_APP_ENV` | AI Engine | `AppEnvironment` | No | `development` | `development`, `test`, `evaluation`, `staging`, `production` | No | Startup | `SPEC-015 §6.5` |
| `SENTINEL_VERSION` | AI Engine | `str` | No | `0.2.0` | Non-empty | No | Startup | `SPEC-015 §5.1` |
| `SENTINEL_BUILD_ID` | AI Engine | `str` | No | `spec-002-local` | Non-empty | No | Startup | `SPEC-013 §16.1` |
| `SENTINEL_HOST` | AI Engine | `str` | No | `0.0.0.0` | Bind IP | No | Startup | `SPEC-015 §5.2` |
| `SENTINEL_PORT` | AI Engine | `int` | No | `8000` | `1..65535` | No | Startup | `SPEC-015 §5.2` |
| `SENTINEL_LOG_LEVEL` | AI Engine | `str` | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | No | Startup | `SPEC-014 §6.2` |
| `SENTINEL_STARTUP_RECOVERY_MODE` | AI Engine | `StartupRecoveryMode` | No | `resume` | `resume`, `pause` | No | Startup | `SPEC-013 §11.3` |
| `SENTINEL_SHUTDOWN_GRACE_SECONDS` | AI Engine | `float` | No | `25.0` | `(0.0, 300.0]` | No | Startup | `SPEC-013 §11.3` |

## 2. Database (`SENTINEL_DATABASE__*`)

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `SENTINEL_DATABASE__URL` | AI Engine | `str` | No | `sqlite+aiosqlite:///:memory:` | SQLite or PostgreSQL DSN | Yes (if DSN has password) | Startup | `SPEC-015 §11` |
| `SENTINEL_DATABASE__ECHO` | AI Engine | `bool` | No | `false` | `true`, `false` | No | Startup | `SPEC-015 §11` |
| `SENTINEL_DATABASE__POOL_SIZE` | AI Engine | `int` | No | `5` | `1..100` (PostgreSQL) | No | Startup | `SPEC-015 §11.2` |
| `SENTINEL_DATABASE__MAX_OVERFLOW` | AI Engine | `int` | No | `10` | `0..100` (PostgreSQL) | No | Startup | `SPEC-015 §11.2` |
| `SENTINEL_DATABASE__POOL_TIMEOUT` | AI Engine | `float` | No | `30.0` | `(0.0, 300.0]` | No | Startup | `SPEC-015 §11.2` |
| `SENTINEL_DATABASE__POOL_RECYCLE` | AI Engine | `int` | No | `1800` | `60..86400` | No | Startup | `SPEC-015 §11.2` |

## 3. Model Provider (`SENTINEL_MODEL__*`)

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `SENTINEL_MODEL__PROVIDER` | AI Engine | `ModelProviderType` | No | `mock` | `mock`, `openai_compatible`, `ollama`, `anthropic` | No | Runtime API | `SPEC-015 §12` |
| `SENTINEL_MODEL__MODEL_NAME` | AI Engine | `str` | No | `mock-sre-v1` | Non-empty | No | Runtime API | `SPEC-015 §12` |
| `SENTINEL_MODEL__BASE_URL` | AI Engine | `str \| None` | No | `None` | `http://` or `https://` | No | Runtime API | `SPEC-015 §12` |
| `SENTINEL_MODEL__API_KEY` | AI Engine | `SecretStr \| None` | No | `None` | Provider key | **Yes** | Runtime API | `SPEC-015 §12` |
| `SENTINEL_MODEL__TEMPERATURE` | AI Engine | `float` | No | `0.0` | `0.0..1.0` | No | Runtime API | `SPEC-015 §12` |
| `SENTINEL_MODEL__MAX_TOKENS` | AI Engine | `int` | No | `2048` | `128..32768` | No | Runtime API | `SPEC-015 §12` |

## 4. Observability Providers (`SENTINEL_OBSERVABILITY__<LOKI|PROMETHEUS|TEMPO>__*`)

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `...__ENABLED` | AI Engine | `bool` | No | `false` | `true`, `false` | No | Runtime API | `SPEC-015 §13` |
| `...__BASE_URL` | AI Engine | `str` | No | `http://<provider>:<port>` | Validated URL | No | Runtime API | `SPEC-015 §13` |
| `...__AUTH_HEADER` | AI Engine | `str \| None` | No | `None` | Max 64 chars | No | Runtime API | `SPEC-015 §13` |
| `...__AUTH_TOKEN` | AI Engine | `SecretStr \| None` | No | `None` | Bearer/header token | **Yes** | Runtime API | `SPEC-015 §13` |
| `...__MAX_RESULTS_PER_QUERY` | AI Engine | `int` | No | `50` | `1..500` | No | Runtime API | `SPEC-015 §13` |

## 5. Execution Limits (`SENTINEL_LIMITS__*`) & Concurrency

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `SENTINEL_LIMITS__MAX_DURATION_SECONDS` | AI Engine | `float` | No | `120.0` | `(0.0, 3600.0]` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__MAX_ITERATIONS` | AI Engine | `int` | No | `5` | `1..25` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__MAX_TOOL_CALLS` | AI Engine | `int` | No | `20` | `1..200` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__MAX_EVIDENCE_ITEMS` | AI Engine | `int` | No | `100` | `1..1000` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__MAX_SNIPPET_CHARS` | AI Engine | `int` | No | `2000` | `128..16384` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__PROVIDER_TIMEOUT_SECONDS` | AI Engine | `float` | No | `10.0` | `(0.1, 120.0]` | No | Startup | `SPEC-015 §14` |
| `SENTINEL_LIMITS__MAX_RESPONSE_BYTES` | AI Engine | `int` | No | `5242880` | `1024..52428800` | No | Startup | `SPEC-010 §14` |
| `SENTINEL_MAX_SSE_CONNECTIONS` | AI Engine | `int` | No | `10` | `1..200` | No | Startup | `SPEC-008 §14` |
| `SENTINEL_MAX_CONCURRENT_INVESTIGATIONS` | AI Engine | `int` | No | `4` | `1..64` | No | Startup | `SPEC-013 §19` |
| `SENTINEL_MAX_CONCURRENT_PROVIDER_REQUESTS` | AI Engine | `int` | No | `4` | `1..32` | No | Startup | `SPEC-010 §14` |

## 6. Security & Internal Telemetry (`SENTINEL_*`, `SENTINEL_OTEL__*`)

| Setting | Owner | Type | Required | Default | Range / Values | Secret | Reload | Spec |
|---|---|---|---|---|---|---|---|---|
| `SENTINEL_AUTH_ENABLED` | AI Engine / Go | `bool` | No | `false` (auto-enabled outside `development`) | `true`, `false` | No | Startup | `SPEC-011` |
| `SENTINEL_INTERNAL_TOKEN` | Shared | `SecretStr \| None` | Non-dev | `None` | Non-empty | **Yes** | Startup | `SPEC-011` |
| `SENTINEL_ENCRYPTION_KEY` | AI Engine | `SecretStr \| None` | Non-dev | `None` | Key material | **Yes** | Startup | `SPEC-011` |
| `SENTINEL_ENCRYPTION_KEY_ID` | AI Engine | `str` | No | `v1` | `1..32` chars | No | Startup | `SPEC-011` |
| `SENTINEL_ENCRYPTION_KEYS` | AI Engine | `dict[str, SecretStr]` | No | `{}` | JSON map | **Yes** | Startup | `SPEC-013 §8.4` |
| `SENTINEL_OTEL__ENABLED` | AI Engine | `bool` | No | `false` | `true`, `false` | No | Startup | `SPEC-014 §5.3` |
| `SENTINEL_OTEL__SERVICE_NAMESPACE` | AI Engine | `str` | No | `sentinelai-internal` | `1..64` chars | No | Startup | `SPEC-014 §5.3` |
| `SENTINEL_OTEL__OTLP_ENDPOINT` | AI Engine | `str` | No | `http://otel-collector:4317` | `http://` or `https://` | No | Startup | `SPEC-014 §5.3` |

## 7. Frontend (`frontend/`)

| Setting | Owner | Type | Required | Default | Secret | Spec |
|---|---|---|---|---|---|---|
| `API_INTERNAL_URL` | Frontend (SSR) | `str` | No | `http://app:8000` | No | `SPEC-015 §16.3` |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend (Browser) | `str` | No | `""` | No | `SPEC-015 §16.1` |
