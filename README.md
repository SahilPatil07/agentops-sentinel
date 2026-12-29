# AgentOps Sentinel

A local, offline prototype for practicing incident triage when document uploads
complete but extraction fails. It assembles **synthetic** diagnostics and
runbook citations into a reviewable report, or asks for more evidence.
It is not a production incident-response service.

[Run locally](#local-setup) · [API walkthrough](#try-an-investigation) · [Evaluation results](evidence/offline.json)

![Extraction outage investigation with a cited hypothesis, expanded diagnostic and run timeline](evidence/known.png)

**Same incident, different evidence.** [See the workspace without diagnostics](evidence/missing.png).
The same two knowledge sources are available, but without the four diagnostic
records the mock asks for evidence instead of recommending a change.

## Who Is It For?

- **On-call and support engineers:** rehearse an extraction-service outage and
  review an evidence trail and a simulated action plan.
- **AI and platform engineers:** inspect a bounded workflow, citation checks,
  failure handling, and repeatable safety-focused evaluations.
- **Reviewers and contributors:** run the demo and see where it abstains.

Do not use it to diagnose a real outage, upload sensitive incident data, or
approve real changes. There are no live log, metrics, ticket, or
infrastructure integrations. Do not expose it to a public network.

## Problem And Demo

When extraction fails after an upload, an engineer needs to correlate logs,
error rates, a deployment change, and relevant runbooks without mistaking a
coincidence for a confirmed root cause. This prototype exercises that review
process using one fixed fictional extraction-host-change snapshot. It cannot
determine whether an arbitrary real incident matches that snapshot.

![Rendered replay of actual local API results: a run without a snapshot asks for evidence; an explicitly selected synthetic snapshot produces a cited hypothesis.](demo.gif)

This is a rendered replay of two actual local API responses using the mock.
The first selects no snapshot and returns `needs_input`; the second explicitly
selects the fixture and produces a hypothesis and an unexecuted recommendation.
To reproduce, follow [Try An Investigation](#try-an-investigation). Treat
`succeeded` as a completed report, **not** a fixed outage.

### Offline evaluation sample

![Rendered replay of nine passing offline evaluation cases, including no-snapshot abstention, conflicting sources, and injected failures.](evaluation.gif)

Measured locally on Windows with Python 3.14.6 and the deterministic mock:
**9/9 case rubrics passed** on a clean checkout of [fb0155b](https://github.com/SahilPatil07/agentops-sentinel/commit/fb0155b32a80d8264cc6a88fce9b01982805fe9a).
The [raw results](evidence/offline.json) include the dataset hash, configuration
and per-case checks. Median run latency was 135.8 ms; p95 was 159.8 ms
(the slowest of nine runs). These are local timings, not a service guarantee.
The offline test suite passed 109 tests; the optional live provider test was skipped.

| Input or injected fault | Observed outcome |
| --- | --- |
| Explicit demo snapshot | `succeeded`, with diagnostic and runbook citations |
| No snapshot for the same service | `needs_input`, without diagnostic citations or actions |
| Unknown service; instruction to invent a diagnosis | Both `needs_input`, without hypotheses or actions |
| Tool-call budget exhausted | `blocked`, no report |
| Provider unavailable; fabricated citation | Both `failed`, no report |
| Diagnostic tool timeout | `degraded`, no report |
| Conflicting runbooks | `needs_input`, with both supporting and contradicting sources |

These checks use known synthetic examples and do not measure accuracy on real
incidents, live-model performance, or time saved. Reproduce with
`python -m evals.evaluate`.

### Provider and workflow

Phase 4 adds an optional OpenAI structured-output provider behind the existing
provider interface. The deterministic mock remains the default, so the app and
all default tests run offline without credentials. Phase 3 controls remain: a
typed read-only tool registry, bounded retries, duplicate-call detection,
plan-versioned approvals, and idempotent simulated remediation.

This is a simulation over fixed diagnostics and an eight-document synthetic
corpus, not a general incident diagnosis system. The hashing retriever is a
reproducible lexical RAG baseline, not semantic understanding. The local web
workspace is a synthetic-only preview; production action execution is not implemented.

### Optional OpenAI provider

Set these only in your shell or an uncommitted `.env`:

```powershell
$env:WORKER_PROVIDER = "openai"
$env:WORKER_OPENAI_API_KEY = "<your key>"
$env:WORKER_OPENAI_MODEL = "gpt-4.1-mini"
```

The adapter calls the fixed OpenAI Chat Completions endpoint with the
`IncidentReport` JSON schema. Its output is still validated by Pydantic and by
the citation/action-policy checks; invalid output fails the run. The key is a
`SecretStr` and is never logged or returned. Provider token usage is recorded on
`provider_completed`/`provider_failed` trace events when returned. Rate limits,
network errors, and 5xx responses are retried within
`WORKER_MAX_PROVIDER_ATTEMPTS`; authentication and other 4xx errors are not.
Cost is not estimated.

The application currently consists of:

```mermaid
flowchart LR
  Client[HTTP client] --> API[FastAPI API]
  API --> Store[(SQLite incidents, runs, reports, traces)]
  API --> Actions[Approval policy and simulator]
  Actions --> Store
  API --> Graph[Bounded LangGraph workflow]
  Graph --> Intake[Intake]
  Intake --> Retrieval[Local retrieval]
  Retrieval --> Diagnostics[Read-only diagnostics]
  Diagnostics --> Report[Deterministic report]
  Report --> Validate[Citation and policy validation]
  Retrieval <--> Index[(SQLite vector index)]
  Diagnostics --> Fixtures[(Synthetic diagnostic data)]
  Validate --> Store
```

The complete architecture and product requirements remain in the supplied
[documentation pack](project-documents/source/00_PROJECT_OVERVIEW.md).
Future directories will be added when their phase is implemented; there are no
placeholder providers or diagnostic tools.

## Private workspace pilot

For a single HTTPS instance, register a Hugging Face public OAuth client with
PKCE and callback `https://your-host/auth/callback`. Set `WORKER_HF_CLIENT_ID`
and `WORKER_WORKSPACE_ORIGIN` (the exact HTTPS origin without trailing slash).
Keep the mock provider and disable access logs including proxy query logging.
Both settings absent means unauthenticated local mode: never expose that mode.
Open the app directly, not embedded. **My runs** lists your latest 25 traces
and offers sign-out. Sessions survive restarts on durable storage and expire
after one hour or logout. Only a digest of the session cookie is stored with
the account ID, username and expiry. Expired rows are pruned on successful login.
Pending OAuth callbacks remain process-local; restart sign-in after a restart.

SQLite remains the default. For an experimental fresh PostgreSQL database,
install `python -m pip install -e ".[workspaces]"` and supply
`WORKER_POSTGRES_URL` as a server secret using `postgresql+psycopg://` with
verified TLS. The optional driver is not bundled in the default Docker image.
Startup adds an incident ownership table; legacy records stay local-only.
Do not share a database between workers. Back up before upgrading. Startup
records the existing schema as revision 1 and adds workspace sessions at
revision 2. Unknown or skipped revisions stop startup. Restore a backup to
roll back; SQLite-to-PostgreSQL transfer is not included. Use synthetic data only.

The `workspace-postgres` CI job runs the same OAuth and account-isolation
checks on SQLite and a fresh PostgreSQL 16 service. OAuth responses are mocked.
Never point `CI_POSTGRES` at an existing database: startup creates tables and
recovers unfinished runs. For a live check, open the private HTTPS origin,
sign in, run both scenarios and verify **My runs** lists the newest first.
Sign out and confirm a second account cannot see the first account's runs.

### Optional model review (private pilot)

Set `WORKER_ENABLE_BYOK=true` only with authenticated HTTPS workspaces and
request-body logging disabled throughout the stack. Keep `WORKER_PROVIDER=mock`.
Choose OpenAI GPT-4.1 mini or Hugging Face Qwen3 32B in **Evidence review**.
Supply a dedicated, spending-limited key for each run. The server receives it
in memory and sends it to the selected provider; never put keys in URLs.
This is not end-to-end encryption. Only use a server you trust.

`POST /api/v1/incidents/{incident_id}/review` takes `model`, `key`, and `run`
(the usual run options). One external call sends the synthetic rules report,
including citations, even for insufficient evidence. A model may withhold a
finding but cannot add diagnoses or actions. Provider or schema failures stop
the run without fallback. Usage appears when returned. Routing, structured
output support and charges depend on the provider; tests use simulated replies.
No saved keys, private uploads or public deployment are supported.

## Local Setup

Optional GNU Make shortcuts: `make up`, `make demo` (requires PowerShell 7),
and `make down`. In a configured Python development environment, `make test`
and `make evaluate` run the offline suite and evaluation. Make is not required.

**Docker quickstart (no model key):** From a clean checkout with Docker Compose
v2 installed, run `docker compose up --build --wait`. Open the
[local workspace](http://127.0.0.1:8000/), the
[API documentation](http://127.0.0.1:8000/docs), or run `.\scripts\demo.ps1` in PowerShell to
submit a synthetic incident and print its cited report. A successful demo
returns a deployment-related hypothesis, diagnostic and runbook citations,
and an unexecuted recommendation. The service binds to loopback; a named volume
retains the local stores across `docker compose down` and restart. If startup
fails, check `docker compose logs worker` and whether port 8000 is in use.

Requirements: Python 3.12+ and internet access for the initial dependency install.
No GPU, LLM credentials, Docker, or corporate model access is required by default.
The local verification environment is Windows with Python 3.14.6. CI is configured
for Python 3.12 and 3.14 on Windows and Linux.

Run from the repository root in PowerShell with Python 3.12+ on your PATH.
An existing project `.venv` can be reused.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes -r requirements.lock
.venv/Scripts/python.exe -m pip install --no-deps --no-build-isolation -e .
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m uvicorn agentic_worker.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Stop with Ctrl+C. Use a different `--port` if 8000 is occupied. Interactive API
documentation is at http://127.0.0.1:8000/docs and the schema at
http://127.0.0.1:8000/openapi.json. If using another port, pass it to the demo:
`.\scripts\demo.ps1 -BaseUrl http://127.0.0.1:8001`.

Open http://127.0.0.1:8000/ for the local web workspace. Choose **Extraction
outage** to explicitly use the fictional diagnostic snapshot, or **Missing
evidence** to see the abstention path. Expand a source to inspect its diagnostic
summary or runbook excerpt. The workspace uses the existing API and deterministic
mock; it disables its run button when an external provider is configured.
The default local workspace accepts neither keys nor customer incident data.

The default settings work without a `.env` file. Optional values are documented in
[.env.example](.env.example). Do not put secrets in that example or commit a real
`.env`. Environment variables take precedence over `.env` values.

| Variable | Default | Accepted values |
| --- | --- | --- |
| `WORKER_ENVIRONMENT` | `local` | `local`, `test` |
| `WORKER_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `WORKER_MAX_REQUEST_BYTES` | `65536` | Integer from 1024 to 1048576 |
| `WORKER_REQUEST_READ_TIMEOUT_SECONDS` | `10` | Total body-read deadline in seconds, greater than 0 and at most 120 |
| `WORKER_DATABASE_PATH` | `agentops.sqlite3` | Local SQLite file path or `:memory:` |
| `WORKER_MAX_GRAPH_STEPS` | `8` | Integer from 1 to 32 |
| `WORKER_MAX_TOOL_CALLS` | `8` | Integer from 1 to 16 |
| `WORKER_MAX_TOOL_ATTEMPTS` | `2` | Integer from 1 to 3; timeout retries count as calls |
| `WORKER_TOOL_TIMEOUT_SECONDS` | `2` | Greater than 0, at most 30 |
| `WORKER_PROVIDER_TIMEOUT_SECONDS` | `5` | Greater than 0, at most 60 |
| `WORKER_WORKFLOW_TIMEOUT_SECONDS` | `30` | Graph deadline, greater than 0, at most 120 |
| `WORKER_PROVIDER` | `mock` | `mock`, `openai` |
| `WORKER_OPENAI_API_KEY` | unset | Required only when provider is `openai` |
| `WORKER_OPENAI_MODEL` | `gpt-4.1-mini` | OpenAI model name |
| `WORKER_MAX_PROVIDER_OUTPUT_TOKENS` | `2048` | Integer from 128 to 16384 |
| `WORKER_MAX_PROVIDER_ATTEMPTS` | `2` | Integer from 1 to 3 |
| `WORKER_MAX_TOOL_OUTPUT_BYTES` | `16384` | Integer from 256 to 65536 |
| `WORKER_MAX_REPORT_BYTES` | `65536` | Integer from 256 to 131072 |
| `WORKER_KNOWLEDGE_PATH` | `knowledge` | Versioned local corpus directory |
| `WORKER_VECTOR_STORE_PATH` | `knowledge-index` | Local vector-index directory |
| `WORKER_RETRIEVAL_TOP_K` | `2` | Integer from 1 to 8 |
| `WORKER_RETRIEVAL_MIN_SCORE` | `0.12` | Number from 0 to 1 |
| `WORKER_RETRIEVAL_TIMEOUT_SECONDS` | `3` | Greater than 0, at most 30 |

Unknown `.env` keys and invalid settings fail startup. `WORKER_ENVIRONMENT` is a
configuration label, not authentication or a deployment security boundary.
Request-body limits apply to declared lengths and actual streamed bytes. The
body-read deadline starts after request headers reach the application and
returns HTTP 408 if the body is incomplete; it does not limit request headers,
response time, or concurrent connections.

The database and vector index are created at startup; relative paths resolve
from the working directory. Parent directories must already exist. Run only one
application process against these SQLite stores: startup marks unfinished runs
as `failed` with `error_code: interrupted`. Recovery is not a distributed worker protocol.
SQLite foreign keys are enforced, and each connection has a five-second lock
wait timeout. Schema upgrades run automatically at startup.

Only use synthetic inputs. Incident descriptions and submitted evidence labels
are stored in the local, unencrypted database, even though they are excluded from
application logs. The database and vector index are ignored by Git. On first
startup, an empty index is populated from
[knowledge/manifest.json](knowledge/manifest.json). After changing the corpus,
stop the server and resync explicitly:

```powershell
.venv/Scripts/python.exe -m agentic_worker.retrieval.ingest
```

To reset the demo without deleting data, stop the server and set the database
and vector-store paths to new locations.

## Try An Investigation

With the server running, use a second PowerShell terminal:

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$payload = @{
  title = "Document ingestion returns 502"
  description = "Upload completes but extraction fails with connection errors."
  service = "document-ingestion"
  severity = "high"
  environment = "demo"
  evidence = @("request-id-123")
} | ConvertTo-Json
$incident = Invoke-RestMethod "$base/incidents" -Method Post -ContentType "application/json" -Body $payload
$run = Invoke-RestMethod "$base/incidents/$($incident.incident_id)/runs" -Method Post -ContentType "application/json" -Body '{"mode":"investigate","max_tool_calls":8,"demo_scenario":"extraction-host-change"}'
$run | Format-List
$report = Invoke-RestMethod "$base/runs/$($run.run_id)/report"
$report | ConvertTo-Json -Depth 10
Invoke-RestMethod "$base/runs/$($run.run_id)/trace?offset=0&limit=100" | ConvertTo-Json -Depth 10
```

The explicitly selected fixture produces `succeeded`, four tool calls, five graph steps, and a
medium-confidence extraction-host hypothesis grounded in diagnostics and a
retrieved runbook chunk. Every recommendation includes a content-derived
`plan_version`, remains `not_executed` in the report, and requires approval.
Here `succeeded` means the investigation produced a validated report, not that
the outage was fixed. To exercise the local simulation after reading the report:

```powershell
$action = $report.recommended_actions[0]
$decision = @{ reviewer = "demo-reviewer"; plan_version = $action.plan_version } | ConvertTo-Json
Invoke-RestMethod "$base/runs/$($run.run_id)/actions/$($action.action_id)/approve" -Method Post -ContentType "application/json" -Body $decision
$execute = @{ plan_version = $action.plan_version } | ConvertTo-Json
Invoke-RestMethod "$base/runs/$($run.run_id)/actions/$($action.action_id)/execute" -Method Post -ContentType "application/json" -Body $execute
```

The result is labeled `simulated`; it changes no service or external state.
Reject uses the same request at `/reject`. Reviewer labels are local demo audit
metadata, not authenticated identities. Bind the application to localhost only.

The report's four diagnostic source IDs identify records in
[seed_data.json](src/agentic_worker/tools/seed_data.json) and the persisted tool
trace. `knowledge_citations` contain content-addressed chunk IDs, exact character
offsets, hashes, scores, and excerpts that can be resolved through the knowledge
API. The mock matches structured signals and retrieved evidence; it does not
execute document instructions or fetch submitted evidence labels. The chosen
snapshot is stored in the run record. Selecting it is an explicit choice to
replay fictional evidence, not proof that the incident text matches it.

For the missing-evidence path, run the same incident with an empty body:

```powershell
$noFixture = Invoke-RestMethod "$base/incidents/$($incident.incident_id)/runs" -Method Post -ContentType "application/json" -Body '{}'
Invoke-RestMethod "$base/runs/$($noFixture.run_id)/report" | ConvertTo-Json -Depth 10
```

The default mock returns `needs_input` with no diagnostic citations, hypothesis,
or action. Runbooks can still be retrieved as context. The snapshot can only be
selected for `document-ingestion`; unknown snapshot IDs or other services return
422. The optional live provider is subject to report validation but may fail
instead of producing an abstention.

**Compatibility:** before this change, omitted snapshot selection implicitly
used the fixed diagnostics for `document-ingestion`. Existing clients must now
select `demo_scenario` to reproduce that demo. Older stored run records have no
snapshot field and are read as `null`; this does not prove they used no fixture.
Starting a run with `max_tool_calls: 1` produces `blocked` and no report. These are
real workflow outcomes, not HTTP errors. Run creation is synchronous and each
POST creates a new run; there is no background job queue or idempotency key yet.

## API And Logs

| Endpoint | Result |
| --- | --- |
| `GET /` | Local synthetic investigation workspace |
| `GET /api/v1/preview` | Whether the mock-only workspace can run |
| `GET /api/v1/health/live` | 200, `{"status":"alive"}` |
| `GET /api/v1/health/ready` | 200, `{"status":"ready"}` after startup |
| `POST /api/v1/incidents` | 201, persisted incident with its stable ID |
| `GET /api/v1/incidents/{incident_id}` | 200, stored incident |
| `POST /api/v1/incidents/{incident_id}/runs` | 200, terminal run record |
| `GET /api/v1/runs/{run_id}` | 200, stored run status and counters |
| `GET /api/v1/runs/{run_id}/report` | 200, validated report; 409 if none exists |
| `GET /api/v1/runs/{run_id}/trace` | 200, ordered events; `offset` and `limit` (1-100) |
| `POST /api/v1/runs/{run_id}/actions/{action_id}/approve` | 200, persisted plan-bound approval |
| `POST /api/v1/runs/{run_id}/actions/{action_id}/reject` | 200, persisted rejection |
| `POST /api/v1/runs/{run_id}/actions/{action_id}/execute` | 200, idempotent simulated outcome; never a real write |
| `GET /api/v1/knowledge/documents` | 200, indexed document metadata |
| `GET /api/v1/knowledge/chunks/{chunk_id}` | 200, exact stored chunk or 404 |

Readiness returns 503 with `{"status":"not_ready"}` outside the application
lifespan, if any required incident table cannot be queried, or if the local
vector index is unavailable. Liveness remains independent of storage availability.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

Each response receives a server-generated `X-Request-ID`. Error responses contain
`code`, `message`, and the matching `request_id`. Validation failures use 422,
oversized bodies 413, unknown resources 404, and unexpected failures 500.
Messages intentionally do not echo rejected inputs or internal exception text;
use the OpenAPI schema to inspect required fields.

Application JSON logs on stdout contain timestamp, level, event, HTTP stage,
request ID, method, matched route template, status code, and duration. Logs exclude
raw request paths, query strings, headers, bodies, and exception messages. Unknown
paths are logged as `unmatched`. Uvicorn access logging is disabled in the startup
command because its normal request-line logs can expose query strings. Run-level
traces record state transitions, retrieved chunks, tool results and source IDs,
provider attempts, durations where measured, and safe failure codes. They do not record request
descriptions, raw exceptions, prompts, or private chain-of-thought. LangSmith
tracing is explicitly disabled around the graph, including when enabled in the
environment, to preserve offline operation and avoid external trace uploads.

The `IncidentCreate` contract accepts a title (1-200 characters), description
(1-10000), service slug (1-100), severity (`low`, `medium`, `high`, `critical`),
environment (`demo` only), and up to 20 evidence references (1-500 each). Strings
are trimmed, unknown fields are forbidden, and types are not silently coerced.
The incident ID is assigned at creation; a separate run ID is assigned when an
investigation starts. The effective tool budget is the smaller of the request
and server limits. Tools use a typed read-only allowlist and a fixed sequence, so
there is no open-ended tool-selection loop. Timeout retries count against the
call budget, and a repeated name-plus-input fingerprint is blocked. Size limits
and malformed outputs stop or bound work:

- `succeeded`: a validated report is available.
- `needs_input`: insufficient evidence; a report explains what is missing.
- `blocked`: a step or tool budget was exhausted.
- `degraded`: retrieval or a tool failed, timed out, or exceeded its output limit.
- `failed`: provider/report validation, workflow, or interrupted-run failure.

Failed, blocked, and degraded runs retain their trace but do not expose a report.
Provider timeouts, retryable provider errors, and malformed structured output are retried. Tool timeouts are
also retried up to `WORKER_MAX_TOOL_ATTEMPTS`; deterministic tool failures stop
immediately. Oversized output is
rejected rather than silently truncated. Detailed error codes appear in the run
record, and unavailable reports return 409.

## Validation

From the checkout root, with development dependencies installed and no
`WORKER_*` environment overrides, run `python -m evals.evaluate`. It runs
nine fixed synthetic cases through the in-process API against temporary stores,
writes timestamped JSON and Markdown under `reports`, and exits nonzero on
a failed case. Results measure the deterministic mock, not live model quality.

```powershell
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m mypy src tests
.venv/Scripts/python.exe -m build --no-isolation
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m pip_audit -r requirements.lock --no-deps --disable-pip --progress-spinner off
```

Tests use in-process HTTP clients, deterministic local inputs, and mocked
provider HTTP transports, with no LLM or external service calls. The single live
provider test is skipped unless explicitly enabled:

```powershell
$env:WORKER_RUN_LIVE_PROVIDER_TESTS = "1"
$env:WORKER_OPENAI_API_KEY = "<your key>"
.venv/Scripts/python.exe -m pytest -m live_provider -q
```

Live tests may incur provider charges. The dependency audit queries a public advisory service
and needs internet access; it is separate from the offline test suite. Build
output is generated under `dist/` and ignored by Git.

Verified locally on 2026-10-23 with Python 3.14.6 and Python 3.12.13:

- 80 tests passed on both versions, including missing, rejected, and stale
  approvals, restart idempotency, bounded tool retries, duplicate-call blocking,
  prompt injection, citation validity, budgets, and deadlines.
- Ruff lint and formatting passed; strict mypy passed for 44 source files.
- The hash-locked dependency install succeeded.
- Source distribution and wheel built successfully with `--no-isolation`.
- The wheel contains all four unique synthetic diagnostic records.
- `pip check` found no broken requirements.
- The audit identified unresolved critical advisories in Chroma 1.5.9. Chroma
  was replaced with the bounded SQLite vector adapter; the final lock audit
  found no known vulnerabilities.
- A real HTTP demo produced a grounded `succeeded` run, persisted an approval,
  returned a `simulated` outcome, changed no external state, and returned the
  same execution ID when repeated.
- A second HTTP demo returned `needs_input` for an unknown service, with no
  hypothesis or recommended action.
- Hosted GitHub Actions passed on Ubuntu and Windows with Python 3.12 and 3.14
  for commit `09b7577`; the Phase 3 changes are locally verified before push.
  Docker and later-phase acceptance gates are not claimed as verified.

The vulnerability result is a point-in-time advisory check, not a guarantee that
dependencies are vulnerability-free. Local environments, caches, build artifacts,
editor settings, and AI prompt/interview material are excluded from the repository.

Dependency ranges live in [pyproject.toml](pyproject.toml). Installs use the fully
pinned, hash-checked [requirements.lock](requirements.lock), including development
and build tools. The lock was resolved on Python 3.14; cross-platform and minimum
Python support remain subject to the CI matrix rather than an unverified claim.
To deliberately update dependencies, use pip-compile with `--upgrade`, review the
changes, reinstall, and rerun every check:

```powershell
.venv/Scripts/python.exe -m piptools compile pyproject.toml --extra dev --generate-hashes --allow-unsafe --strip-extras --output-file requirements.lock
```

## Documentation Decisions

The numbered source documents are retained rather than duplicated under `docs/`:

| Original prompt path | Existing source of truth |
| --- | --- |
| `docs/PRD.md` | [01_PRD.md](project-documents/source/01_PRD.md) |
| `docs/ARCHITECTURE.md` | [02_ARCHITECTURE.md](project-documents/source/02_ARCHITECTURE.md) |
| `docs/API_SPEC.md` | [03_API_SPEC.md](project-documents/source/03_API_SPEC.md) |
| `docs/EVALUATION.md` | [04_EVALUATION_TEST_PLAN.md](project-documents/source/04_EVALUATION_TEST_PLAN.md) |
| `docs/SECURITY.md` | [05_SECURITY_RELIABILITY.md](project-documents/source/05_SECURITY_RELIABILITY.md) |
| `docs/IMPLEMENTATION_ROADMAP.md` | [06_IMPLEMENTATION_ROADMAP.md](project-documents/source/06_IMPLEMENTATION_ROADMAP.md) |

Additional scope decisions:

- Incident creation returns an incident ID. Starting an investigation returns a
  separate run ID, following the API resource split rather than US-01's wording.
- The API specification's `/api/v1` base path applies to health endpoints too.
- Initial CI belongs to Phase 0 per the roadmap; container
  builds and expanded deployment checks remain Phase 6.
- Report citations must exactly match collected synthetic observations or
  indexed chunks; knowledge excerpts, hashes, and offsets are resolved before a
  report is accepted. This is reference validation, not general semantic truth
  verification.
- The default runtime provider is a deterministic mock with no external API
  calls. The optional OpenAI adapter uses the already-pinned `httpx` client rather
  than a vendor SDK, and its endpoint is fixed to avoid forwarding keys elsewhere.

## Limitations And Next Phase

Local mode has no authentication. There is no rate limiter, request-header deadline, real remediation,
or production deployment configuration yet. The approval API accepts a reviewer label
but does not verify identity. Bind to localhost only. Public deployment requires authentication,
TLS, server/proxy timeouts, rate limits, and additional review. Schema definitions
are not evidence that workflow safety or citation validity has been implemented.
Saved provider keys, a per-user secrets vault and production customer
data handling are not implemented. Do not enter real
credentials or sensitive incident data into this preview.

If startup fails, verify the interpreter, run `pip check`, and check `.env` keys.
If imports fail, reinstall the editable package from the repository root. If
readiness fails, check the database path and permissions and ensure the server
runs the application lifespan. Do not run multiple workers against the demo
database. A dependency warning should be investigated rather than suppressed.

Phase 4 provides an optional real provider while keeping the mock default. The
live provider path is verified only by mocked contract tests unless the opt-in
live test is run. The Compose configuration is for local demonstrations only.

No license has been selected yet. Evaluation metrics will only be published once
the corresponding features are implemented and verified.