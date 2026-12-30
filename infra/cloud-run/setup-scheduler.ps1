<#
.SYNOPSIS
  Mony — Create/Update Cloud Scheduler Job for Daily Cron (/cron/daily)
  Replaces apps/api/vercel.json cron (`0 10 * * *` UTC) using 1 of 3 Free Tier jobs.
  Reads CRON_SECRET directly from GCP Secret Manager without printing it.
.EXAMPLE
  .\infra\cloud-run\setup-scheduler.ps1 -ProjectId "mony-prod-123" -TestRun
#>
param(
  [Parameter(Mandatory = $true)]
  [string]$ProjectId,
  [string]$Region = "us-east1",
  [string]$JobName = "mony-cron-daily",
  [string]$Schedule = "0 10 * * *",
  [switch]$TestRun
)

$ErrorActionPreference = "Stop"

Write-Host "==> Resolving mony-api URL in $Region..." -ForegroundColor Cyan
$apiUrl = (gcloud run services describe mony-api --region=$Region --format="value(status.url)" --project=$ProjectId --quiet).Trim()
if (-not $apiUrl) {
  throw "Could not find Cloud Run service 'mony-api' in $Region."
}

Write-Host "==> Reading CRON_SECRET from Secret Manager (redacted)..." -ForegroundColor Cyan
$cronSecret = (gcloud secrets versions access latest --secret=CRON_SECRET --project=$ProjectId --quiet).Trim()
if (-not $cronSecret) {
  throw "Secret CRON_SECRET is empty. Run sync-secrets.ps1 first."
}

$targetUri = "$apiUrl/cron/daily"
$headersArg = "Authorization=Bearer $cronSecret"

gcloud scheduler jobs describe $JobName --location=$Region --project=$ProjectId --quiet 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  Write-Host "==> Updating existing Cloud Scheduler job '$JobName'..." -ForegroundColor Cyan
  gcloud scheduler jobs update http $JobName `
    --location=$Region `
    --schedule="$Schedule" `
    --time-zone="Etc/UTC" `
    --uri="$targetUri" `
    --http-method=GET `
    --update-headers="$headersArg" `
    --attempt-deadline=300s `
    --project=$ProjectId --quiet
} else {
  Write-Host "==> Creating Cloud Scheduler job '$JobName' ($Schedule UTC -> $targetUri)..." -ForegroundColor Cyan
  gcloud scheduler jobs create http $JobName `
    --location=$Region `
    --schedule="$Schedule" `
    --time-zone="Etc/UTC" `
    --uri="$targetUri" `
    --http-method=GET `
    --headers="$headersArg" `
    --attempt-deadline=300s `
    --project=$ProjectId --quiet
}

if ($TestRun) {
  Write-Host "==> Triggering manual test execution of '$JobName'..." -ForegroundColor Cyan
  gcloud scheduler jobs run $JobName --location=$Region --project=$ProjectId --quiet
}

Write-Host "Done! Cloud Scheduler job '$JobName' is active (1 of 3 Free Tier jobs)." -ForegroundColor Green
