param([string]$BaseUrl = 'http://127.0.0.1:8000')

$ErrorActionPreference = 'Stop'
$api = "$($BaseUrl.TrimEnd('/'))/api/v1"
$payload = @{
    title = 'Document ingestion returns 502'
    description = 'Upload completes but extraction fails with connection errors.'
    service = 'document-ingestion'
    severity = 'high'
} | ConvertTo-Json
$incident = Invoke-RestMethod "$api/incidents" -Method Post -ContentType application/json -Body $payload
$run = Invoke-RestMethod "$api/incidents/$($incident.incident_id)/runs" -Method Post -ContentType application/json -Body '{"demo_scenario":"extraction-host-change"}'
if ($run.status -ne 'succeeded') { throw "Investigation ended: $($run.status) ($($run.error_code))" }
$report = Invoke-RestMethod "$api/runs/$($run.run_id)/report"
if (!$report.source_citations -or !$report.knowledge_citations) { throw 'Report lacks diagnostic or runbook citations.' }
$report | ConvertTo-Json -Depth 10
