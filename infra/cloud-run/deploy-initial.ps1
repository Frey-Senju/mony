<#
.SYNOPSIS
  Mony — Initial Parallel Deploy to Google Cloud Run (us-east1 · 100% Free Tier)
  Builds mony-api & mony-web remotely via Cloud Build (no local Docker required),
  deploys both services with Free Tier guardrails (--min-instances=0 --max-instances=2),
  wires CORS/FRONTEND_URL/BACKEND_URL, and runs health smoke tests.
.EXAMPLE
  .\infra\cloud-run\deploy-initial.ps1 -ProjectId "mony-prod-123"
#>
param(
  [Parameter(Mandatory = $true)]
  [string]$ProjectId,
  [string]$Region = "us-east1",
  [string]$ArRepo = "mony",
  [string]$Tag = "initial",
  [string]$EnvFile = ".env.cloudrun.local"
)

$ErrorActionPreference = "Stop"

$apiSa = "mony-api-sa@$ProjectId.iam.gserviceaccount.com"
$webSa = "mony-web-sa@$ProjectId.iam.gserviceaccount.com"
$apiImage = "$Region-docker.pkg.dev/$ProjectId/$ArRepo/mony-api:$Tag"
$webImage = "$Region-docker.pkg.dev/$ProjectId/$ArRepo/mony-web:$Tag"

# Optional non-sensitive env vars from local file (if present)
$envMap = @{}
if (Test-Path $EnvFile) {
  Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
      $idx = $line.IndexOf("=")
      $k = $line.Substring(0, $idx).Trim()
      $v = $line.Substring($idx + 1).Trim()
      if ($v) { $envMap[$k] = $v }
    }
  }
}

$dbSchema = if ($envMap.ContainsKey("DB_SCHEMA")) { $envMap["DB_SCHEMA"] } else { "mony" }
$dbPoolMode = if ($envMap.ContainsKey("DB_POOL_MODE")) { $envMap["DB_POOL_MODE"] } else { "null" }
$uvicornWorkers = if ($envMap.ContainsKey("UVICORN_WORKERS")) { $envMap["UVICORN_WORKERS"] } else { "1" }

$apiEnvPairs = @(
  "DB_SCHEMA=$dbSchema",
  "DB_POOL_MODE=$dbPoolMode",
  "UVICORN_WORKERS=$uvicornWorkers"
)
foreach ($optKey in @("PLUGGY_CLIENT_ID", "PLUGGY_WEBHOOK_SECRET", "RESEND_API_KEY", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT", "SENTRY_DSN")) {
  if ($envMap.ContainsKey($optKey) -and $envMap[$optKey]) {
    $apiEnvPairs += "$optKey=$($envMap[$optKey])"
  }
}

Write-Host "==> [1/5] Building mony-api image via Cloud Build ($apiImage)..." -ForegroundColor Cyan
gcloud builds submit apps/api `
  --tag=$apiImage `
  --project=$ProjectId --quiet

Write-Host "==> [2/5] Deploying mony-api to Cloud Run ($Region · Free Tier)..." -ForegroundColor Cyan
$secretsArg = "DATABASE_URL=DATABASE_URL:latest,JWT_SECRET=JWT_SECRET:latest,ENCRYPTION_KEY=ENCRYPTION_KEY:latest,CRON_SECRET=CRON_SECRET:latest,PLUGGY_CLIENT_SECRET=PLUGGY_CLIENT_SECRET:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest"

gcloud run deploy mony-api `
  --image=$apiImage `
  --region=$Region `
  --platform=managed `
  --service-account=$apiSa `
  --allow-unauthenticated `
  --port=8080 `
  --cpu=1 `
  --memory=1Gi `
  --concurrency=80 `
  --timeout=300 `
  --min-instances=0 `
  --max-instances=2 `
  --cpu-throttling `
  --set-secrets=$secretsArg `
  --set-env-vars=($apiEnvPairs -join ",") `
  --project=$ProjectId --quiet

$apiUrl = (gcloud run services describe mony-api --region=$Region --format="value(status.url)" --project=$ProjectId --quiet).Trim()
Write-Host "    mony-api URL: $apiUrl" -ForegroundColor Green

Write-Host "==> [3/5] Building mony-web image via Cloud Build ($webImage)..." -ForegroundColor Cyan
gcloud builds submit . `
  --config=infra/cloud-run/cloudbuild.web.yaml `
  --substitutions="_IMAGE_URI=$webImage,_NEXT_PUBLIC_API_URL=$apiUrl" `
  --project=$ProjectId --quiet

Write-Host "==> [4/5] Deploying mony-web to Cloud Run ($Region · Free Tier)..." -ForegroundColor Cyan
gcloud run deploy mony-web `
  --image=$webImage `
  --region=$Region `
  --platform=managed `
  --service-account=$webSa `
  --allow-unauthenticated `
  --port=8080 `
  --cpu=1 `
  --memory=512Mi `
  --concurrency=80 `
  --timeout=60 `
  --min-instances=0 `
  --max-instances=2 `
  --cpu-throttling `
  --set-env-vars="NEXT_PUBLIC_API_URL=$apiUrl" `
  --project=$ProjectId --quiet

$webUrl = (gcloud run services describe mony-web --region=$Region --format="value(status.url)" --project=$ProjectId --quiet).Trim()
Write-Host "    mony-web URL: $webUrl" -ForegroundColor Green

Write-Host "==> [5/5] Updating mony-api CORS/FRONTEND_URL/BACKEND_URL & running smoke tests..." -ForegroundColor Cyan
$corsOrigins = "$webUrl,https://mony-kappa.vercel.app"
gcloud run services update mony-api `
  --region=$Region `
  --update-env-vars="FRONTEND_URL=$webUrl,BACKEND_URL=$apiUrl,CORS_ORIGINS=$corsOrigins" `
  --project=$ProjectId --quiet

$apiHealth = Invoke-RestMethod -Uri "$apiUrl/health" -Method Get -TimeoutSec 20
$webHealth = Invoke-RestMethod -Uri "$webUrl/api/health" -Method Get -TimeoutSec 20

Write-Host ""
Write-Host "===============================================================================" -ForegroundColor Green
Write-Host "Cloud Run Parallel Deploy Complete!" -ForegroundColor Green
Write-Host "  mony-api : $apiUrl  (health: $($apiHealth.status))"
Write-Host "  mony-web : $webUrl  (health: $($webHealth.status))"
Write-Host "  Diagnostics: $apiUrl/health/diagnostics"
Write-Host "===============================================================================" -ForegroundColor Green
