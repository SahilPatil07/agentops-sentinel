"use strict";

const incident = Object.freeze({
  title: "Document ingestion returns 502",
  description: "Upload completes but extraction fails with connection errors.",
  service: "document-ingestion",
  severity: "high",
  environment: "demo",
});

const elements = {
  known: document.getElementById("scenario-known"),
  missing: document.getElementById("scenario-missing"),
  runButton: document.getElementById("run-button"),
  runButtonLabel: document.getElementById("run-button-label"),
  feedback: document.getElementById("feedback"),
  reportStatus: document.getElementById("report-status"),
  reportEmpty: document.getElementById("report-empty"),
  reportContent: document.getElementById("report-content"),
  resultLabel: document.getElementById("result-label"),
  resultSummary: document.getElementById("result-summary"),
  hypothesisSection: document.getElementById("hypothesis-section"),
  hypothesisText: document.getElementById("hypothesis-text"),
  hypothesisRationale: document.getElementById("hypothesis-rationale"),
  missingSection: document.getElementById("missing-section"),
  missingList: document.getElementById("missing-list"),
  actionsSection: document.getElementById("actions-section"),
  actionText: document.getElementById("action-text"),
  evidenceCount: document.getElementById("evidence-count"),
  evidenceList: document.getElementById("evidence-list"),
  activityBadge: document.getElementById("activity-badge"),
  activityEmpty: document.getElementById("activity-empty"),
  activityList: document.getElementById("activity-list"),
  runReference: document.getElementById("run-reference"),
};

let selectedScenario = "known";
let available = false;
let running = false;
const model = document.querySelector("#model");
const credential = document.querySelector("#credential");
model.onchange = () => {
  credential.value = "";
  document.querySelector("#paid").hidden = !model.value;
};
window.addEventListener("pagehide", () => { credential.value = ""; });

function selectScenario(scenario) {
  if (running) return;
  selectedScenario = scenario;
  for (const [name, button] of [["known", elements.known], ["missing", elements.missing]]) {
    const selected = name === scenario;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));
  }
}

function setRunning(value) {
  running = value;
  elements.runButton.disabled = value || !available;
  model.disabled = credential.disabled = value;
  elements.known.disabled = value;
  elements.missing.disabled = value;
  elements.runButtonLabel.textContent = value ? "Investigating…" : "Run investigation";
  elements.runButton.setAttribute("aria-busy", String(value));
}

async function request(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = `Request failed (${response.status}).`;
    try {
      const error = await response.json();
      if (typeof error.message === "string") detail = error.message;
      if (typeof error.request_id === "string") detail += ` Request ID: ${error.request_id}`;
    } catch {
      detail = `Request failed (${response.status}); the server returned an unreadable error.`;
    }
    throw new Error(detail);
  }
  return response.json();
}

function post(path, body) {
  return request(path, {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function setStatus(status) {
  const dot = document.createElement("span");
  elements.reportStatus.replaceChildren(dot, document.createTextNode(` ${status.replaceAll("_", " ").toUpperCase()}`));
  elements.reportStatus.classList.toggle("success", status === "succeeded");
  elements.reportStatus.classList.toggle("caution", status !== "succeeded");
}

function replaceList(target, values) {
  const items = values.map((value) => {
    const item = document.createElement("li");
    item.textContent = value;
    return item;
  });
  target.replaceChildren(...items);
}

function renderEvidence(report) {
  const evidence = [
    ...report.source_citations.map((item) => ({
      id: item.source_id,
      kind: "DIAGNOSTIC",
      text: item.summary,
      metadata: item.tool_name,
    })),
    ...report.knowledge_citations.map((item) => ({
      id: item.document_id,
      kind: "KNOWLEDGE",
      text: item.excerpt,
      metadata: `${item.title} · ${item.stance} · offsets ${item.start}–${item.end}`,
    })),
  ];
  elements.evidenceCount.textContent = `${evidence.length} SOURCES`;
  const entries = evidence.map((source) => {
    const item = document.createElement("li");
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    const kind = document.createElement("span");
    const name = document.createElement("span");
    const metadata = document.createElement("p");
    const text = document.createElement("p");
    kind.className = "evidence-kind";
    kind.textContent = source.kind;
    name.textContent = source.id;
    metadata.className = "evidence-metadata";
    metadata.textContent = source.metadata;
    text.className = "evidence-text";
    text.textContent = source.text;
    summary.append(kind, name);
    details.append(summary, metadata, text);
    item.append(details);
    return item;
  });
  if (!entries.length) {
    const item = document.createElement("li");
    item.textContent = "No sources returned.";
    entries.push(item);
  }
  elements.evidenceList.replaceChildren(...entries);
}

function renderReport(report) {
  elements.reportEmpty.hidden = true;
  elements.reportContent.hidden = false;
  elements.resultLabel.textContent = report.status === "succeeded" ? "EVIDENCE-INFORMED REPORT" : "MORE CONTEXT NEEDED";
  elements.resultSummary.textContent = report.summary;

  const hypothesis = report.hypotheses[0];
  elements.hypothesisSection.hidden = !hypothesis;
  elements.hypothesisText.textContent = hypothesis ? hypothesis.description : "";
  elements.hypothesisRationale.textContent = hypothesis ? hypothesis.confidence_rationale : "";

  elements.missingSection.hidden = report.missing_information.length === 0;
  replaceList(elements.missingList, report.missing_information);
  const action = report.recommended_actions[0];
  elements.actionsSection.hidden = !action;
  elements.actionText.textContent = action ? action.title : "";

  renderEvidence(report);
}

function renderTrace(trace, run) {
  elements.activityEmpty.hidden = true;
  const usage = trace.find(event => event.usage)?.usage;
  elements.activityBadge.textContent = `${run.tool_calls} TOOL CALLS · ${run.model_name}` +
    (usage ? ` · ${usage.total_tokens} TOKENS` : "");
  elements.runReference.textContent = `RUN ${run.run_id}`;
  const important = trace.filter((event) =>
    ["retrieval_completed", "tool_completed", "tool_failed", "provider_completed", "provider_failed", "run_completed", "run_failed"].includes(event.event)
  );
  const labels = {
    retrieval_completed: "Runbook retrieval completed",
    tool_completed: "Diagnostic completed",
    tool_failed: "Diagnostic failed",
    provider_completed: "Report generated",
    provider_failed: "Report provider failed",
    run_completed: "Investigation completed",
    run_failed: "Investigation stopped",
  };
  const entries = important.map((event) => {
    const item = document.createElement("li");
    const text = document.createElement("span");
    text.textContent = labels[event.event] + (event.tool_name ? ` · ${event.tool_name}` : "");
    const time = document.createElement("time");
    time.dateTime = event.timestamp;
    time.textContent = new Date(event.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    item.append(text, time);
    return item;
  });
  elements.activityList.replaceChildren(...entries);
}

async function runInvestigation() {
  if (!available || running) return;
  const key = credential.value;
  credential.value = "";
  if (model.value && !key.trim()) {
    elements.feedback.textContent = "Enter a key for this review.";
    return;
  }
  setRunning(true);
  elements.feedback.textContent = "";
  elements.reportEmpty.hidden = false;
  elements.reportContent.hidden = true;
  elements.activityEmpty.hidden = false;
  elements.activityList.replaceChildren();
  elements.runReference.textContent = "";
  elements.activityBadge.textContent = "IN PROGRESS";
  setStatus("investigating");
  try {
    const created = await post("/api/v1/incidents", incident);
    const options = selectedScenario === "known" ? { demo_scenario: "extraction-host-change" } : {};
    const path = `/api/v1/incidents/${encodeURIComponent(created.incident_id)}`;
    const run = model.value
      ? await post(`${path}/review`, {model: model.value, key, run: options})
      : await post(`${path}/runs`, options);
    const base = `/api/v1/runs/${encodeURIComponent(run.run_id)}`;
    const trace = await request(`${base}/trace?limit=100`);
    renderTrace(trace, run);
    setStatus(run.status);
    if (run.status === "succeeded" || run.status === "needs_input") {
      renderReport(await request(`${base}/report`));
    } else {
      elements.feedback.textContent = `Investigation ended: ${run.status}${run.error_code ? ` (${run.error_code})` : ""}. No report is available.`;
    }
  } catch (error) {
    setStatus("unavailable");
    elements.activityBadge.textContent = "REQUEST FAILED";
    elements.feedback.textContent = error instanceof Error ? error.message : "The investigation could not be completed.";
  } finally {
    setRunning(false);
  }
}

async function checkAvailability() {
  try {
    const [preview, health] = await Promise.all([
      request("/api/v1/preview"),
      request("/api/v1/health/ready"),
    ]);
    if (!preview.available) {
      elements.runButtonLabel.textContent = "Mock provider required";
      elements.feedback.textContent = "This preview is disabled when an external provider is configured. Set WORKER_PROVIDER=mock to use it.";
      return;
    }
    if (health.status !== "ready") throw new Error("The local application is not ready.");
    if (preview.authenticated) {
      document.querySelector("#review").hidden = !preview.byok;
      const account = document.querySelector("#account");
      const profile = await request("/auth/me");
      document.querySelector("#profile").textContent = `@${profile.username}`;
      account.hidden = false;
      account.onclick = async () => {
        try {
          const runs = await request("/api/v1/history");
          document.querySelector("#runs").replaceChildren(...runs.map(run => {
            const item = document.createElement("li");
            const link = document.createElement("a");
            link.href = `/api/v1/runs/${encodeURIComponent(run.run_id)}/trace`;
            link.textContent = `${new Date(run.created_at).toLocaleString()} · ${run.status}`;
            item.append(link);
            return item;
          }));
          document.querySelector("#history").showModal();
        } catch (error) {
          elements.feedback.textContent = error.message;
        }
      };
      document.querySelector("#logout").onclick = async () => {
        try {
          const result = await fetch("/auth/logout", {method: "POST"});
          if (!result.ok) throw new Error("Sign out failed.");
          const login = document.createElement("a");
          login.href = "/";
          login.textContent = "Signed out. Sign in again";
          document.body.replaceChildren(login);
        } catch (error) {
          document.querySelector("#history").close();
          elements.feedback.textContent = error.message;
        }
      };
    }
    available = true;
    setRunning(false);
  } catch (error) {
    elements.runButtonLabel.textContent = "Workspace unavailable";
    elements.feedback.textContent = error instanceof Error ? error.message : "The local application is not ready.";
  }
}

elements.known.addEventListener("click", () => selectScenario("known"));
elements.missing.addEventListener("click", () => selectScenario("missing"));
elements.runButton.addEventListener("click", runInvestigation);
checkAvailability();
