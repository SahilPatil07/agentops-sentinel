# API Specification

Base path: `/api/v1`

Current status: incident, run, report, trace, health, read-only knowledge, and
plan-bound simulated action endpoints below are implemented. Runs use the mock
provider by default or an optional OpenAI structured-output provider. Provider
failures are persisted run outcomes (HTTP 200 with `failed` status), not 502/503
responses. Trace provider events include token `usage` when available.
Knowledge mutation and real remediation remain out of scope. An offline
evaluation CLI exists; there is no evaluation HTTP endpoint.
The OpenAPI schema at `/openapi.json` describes the implemented contracts.

## 1. Create an incident

`POST /incidents`

Request:

``` json
{
  "title": "Document ingestion returns 502",
  "description": "Upload completes but extraction fails with connection errors.",
  "service": "document-ingestion",
  "severity": "high",
  "environment": "demo",
  "evidence": ["request-id-123"]
}
```

Response (201; abbreviated, IDs generated at runtime):

``` json
{
  "incident_id": "inc_...",
  "status": "created"
}
```

The full response also includes the validated input fields and `created_at`.
`GET /incidents/{incident_id}` returns that persisted record, or 404 if missing.
Creating an incident does not start a run; incident and run IDs are separate.

## 2. Start an investigation

`POST /incidents/{incident_id}/runs`

Request:

``` json
{
  "mode": "investigate",
  "max_tool_calls": 8,
  "demo_scenario": "extraction-host-change"
}
```

Response (200; abbreviated, IDs generated at runtime):

``` json
{
  "run_id": "run_...",
  "status": "succeeded"
}
```

Phase 2 runs synchronously and returns the persisted terminal run. The full
record includes incident ID, timestamps, tool/step counters, effective tool
budget, provider/model names, and a nullable error code. Outcomes are `succeeded`,
`needs_input`, `blocked`, `degraded`, or `failed`. HTTP 200 means the operation
returned a run record, not that the investigation succeeded or an action ran.
An interrupted run is marked failed on the next single-process startup.

Requests accept `mode: investigate`, an integer `max_tool_calls` from 1 to 16
(default 8), capped by the server limit, and optional `demo_scenario`. Omitting
the scenario uses no synthetic diagnostic snapshot. The explicitly selected
`extraction-host-change` fixture is allowed only for `document-ingestion`;
unknown values or incompatible services return 422. The selection is persisted
in the run. Older records without this field deserialize as `null`, so `null`
does not identify whether a legacy run used the formerly automatic fixture.
Every valid POST creates a new run.

## 3. Read run status/report

-   `GET /runs/{run_id}`
-   `GET /runs/{run_id}/report`
-   `GET /runs/{run_id}/trace`

The report schema includes summary, status, observed facts, hypotheses with
evidence references and confidence rationale, missing information, simulated
recommended actions, diagnostic source citations, knowledge chunk citations,
and limitations.

Diagnostic citations are validated against collected observations. Knowledge
citations include the document and chunk IDs, stance, content hash, exact source
offsets, excerpt, and retrieval score; each is validated against the persistent
index before a report is accepted.
Actions are simulated proposals with `approval_required: true`, a content-derived
`plan_version`, and `execution_status: not_executed`. The report is immutable;
simulation outcomes are separate persisted records.

Missing runs return 404; a run without a validated report returns 409 from the
report endpoint. Trace pagination accepts `offset >= 0` and `limit` from 1 to
100 (default 100). Events are ordered by sequence and include safe failure codes,
tool observations, and timing metadata rather than raw exception messages.

## 4. Approvals and simulation

-   `POST /runs/{run_id}/actions/{action_id}/approve`
-   `POST /runs/{run_id}/actions/{action_id}/reject`
-   `POST /runs/{run_id}/actions/{action_id}/execute`

Approval request requires reviewer label and plan version. In a
portfolio demo, reviewer identity may be a local demo identity, but must
be clearly documented as not production authentication. Approval and rejection
decisions are persisted with generated IDs and timestamps. Execution requires the
latest decision for the current run, action, and plan version to be `approved`.
Missing or rejected approval returns 403; stale plans and post-execution decisions
return 409. Execution is idempotent and returns a persisted result labeled
`simulated`; it never changes external state.

## 5. Knowledge retrieval

-   `GET /knowledge/documents`
-   `GET /knowledge/chunks/{chunk_id}`

Both implemented endpoints are read-only. A missing chunk returns 404. The local
corpus is synchronized at startup when the index is empty, or explicitly with
`python -m agentic_worker.retrieval.ingest`. No unauthenticated mutation endpoint
is exposed.

## 6. Health and evaluation

-   `GET /health/live`
-   `GET /health/ready`
-   Evaluation CLI: `python -m evals.evaluate` from the checkout root

Readiness checks access to the incident, run, and trace tables and the local
vector index; failure returns 503 without storage details. Liveness does
not depend on storage. The evaluation CLI uses synthetic cases and local stores;
there is no evaluation HTTP route.

## 7. HTTP status conventions

-   200: successful read/action result
-   201: created resource
-   202: accepted asynchronous run
-   400: malformed request
-   401/403: authentication/authorization failure when auth is enabled
-   404: resource not found
-   408: request body was not received within the configured total read deadline
-   409: invalid state transition or stale approval plan
-   422: schema validation failure
-   429: rate limit
-   502/503: upstream provider unavailable
-   500: unexpected internal error with correlation ID, without leaking
    stack traces

## 8. API rules

-   Pydantic schemas for every request and response.
-   Version the API.
-   Use pagination for trace/events if large.
-   Bound request size and evidence count.
-   Redact secrets and sensitive content from logs.
-   Never return provider API keys or raw internal exceptions.
