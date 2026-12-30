<#
.SYNOPSIS
  Mony — Idempotent GCP Bootstrap (Option A: us-east1 · 100% Free Tier)
.EXAMPLE
  .\infra\cloud-run\setup-gcp.ps1 -ProjectId "mony-prod-123"
#>
param(
  [Parameter(Mandatory = $true)]
  [string]$ProjectId,
  [string]$Region = "us-east1",
  [string]$ArRepo = "mony",
  [string]$GithubRepo = "Frey-Senju/mony",
  [string]$WifPool = "github-actions-pool",
  [string]$WifProvider = "github-oidc"
)

$ErrorActionPreference = "Stop"

Write-Host "==> [1/6] Enabling required GCP APIs on project $ProjectId..." -ForegroundColor Cyan
gcloud services enable `
  run.googleapis.com `
  artifactregistry.googleapis.com `
  secretmanager.googleapis.com `
  cloudscheduler.googleapis.com `
  cloudbuild.googleapis.com `
  iam.googleapis.com `
  iamcredentials.googleapis.com `
  --project=$ProjectId --quiet

Write-Host "==> [2/6] Creating Artifact Registry repo ($Region/$ArRepo)..." -ForegroundColor Cyan
gcloud artifacts repositories describe $ArRepo --location=$Region --project=$ProjectId --quiet 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud artifacts repositories create $ArRepo `
    --repository-format=docker `
    --location=$Region `
    --description="Mony Cloud Run container images (web + api)" `
    --project=$ProjectId --quiet
}

Write-Host "==> [3/6] Applying Free Tier cleanup policy (keep latest 2 versions <= 0.5 GB)..." -ForegroundColor Cyan
gcloud artifacts repositories set-cleanup-policies $ArRepo `
  --location=$Region `
  --policy="infra/cloud-run/ar-cleanup-policy.json" `
  --project=$ProjectId --quiet

Write-Host "==> [4/6] Creating least-privilege Service Accounts..." -ForegroundColor Cyan
foreach ($sa in @("mony-api-sa", "mony-web-sa", "mony-deployer-sa")) {
  $email = "$sa@$ProjectId.iam.gserviceaccount.com"
  gcloud iam service-accounts describe $email --project=$ProjectId --quiet 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) {
    gcloud iam service-accounts create $sa --display-name="Mony ($sa)" --project=$ProjectId --quiet
  }
}

$apiSa = "mony-api-sa@$ProjectId.iam.gserviceaccount.com"
$deployerSa = "mony-deployer-sa@$ProjectId.iam.gserviceaccount.com"

gcloud projects add-iam-policy-binding $ProjectId `
  --member="serviceAccount:$apiSa" `
  --role="roles/secretmanager.secretAccessor" --quiet | Out-Null

foreach ($role in @("roles/artifactregistry.writer", "roles/run.admin", "roles/iam.serviceAccountUser", "roles/cloudbuild.builds.editor")) {
  gcloud projects add-iam-policy-binding $ProjectId `
    --member="serviceAccount:$deployerSa" `
    --role=$role --quiet | Out-Null
}

Write-Host "==> [5/6] Configuring Workload Identity Federation for GitHub Actions ($GithubRepo)..." -ForegroundColor Cyan
$projectNumber = (gcloud projects describe $ProjectId --format="value(projectNumber)" --quiet).Trim()

gcloud iam workload-identity-pools describe $WifPool --location="global" --project=$ProjectId --quiet 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud iam workload-identity-pools create $WifPool `
    --location="global" `
    --display-name="GitHub Actions Pool" `
    --project=$ProjectId --quiet
}

gcloud iam workload-identity-pools providers describe $WifProvider `
  --location="global" --workload-identity-pool=$WifPool --project=$ProjectId --quiet 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud iam workload-identity-pools providers create-oidc $WifProvider `
    --location="global" `
    --workload-identity-pool=$WifPool `
    --display-name="GitHub OIDC Provider" `
    --issuer-uri="https://token.actions.githubusercontent.com" `
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository" `
    --attribute-condition="assertion.repository == '$GithubRepo'" `
    --project=$ProjectId --quiet
}

gcloud iam service-accounts add-iam-policy-binding $deployerSa `
  --role="roles/iam.workloadIdentityUser" `
  --member="principalSet://iam.googleapis.com/projects/$projectNumber/locations/global/workloadIdentityPools/$WifPool/attribute.repository/$GithubRepo" `
  --project=$ProjectId --quiet | Out-Null

Write-Host "==> [6/6] Ensuring 6 Free Tier Secret Manager containers exist..." -ForegroundColor Cyan
foreach ($secretName in @("DATABASE_URL", "JWT_SECRET", "ENCRYPTION_KEY", "CRON_SECRET", "PLUGGY_CLIENT_SECRET", "GEMINI_API_KEY")) {
  gcloud secrets describe $secretName --project=$ProjectId --quiet 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) {
    gcloud secrets create $secretName --replication-policy="automatic" --project=$ProjectId --quiet
  }
}

$wifProviderFull = "projects/$projectNumber/locations/global/workloadIdentityPools/$WifPool/providers/$WifProvider"

Write-Host ""
Write-Host "===============================================================================" -ForegroundColor Green
Write-Host "GCP Bootstrap Complete ($Region · 100% Free Tier Profile)" -ForegroundColor Green
Write-Host "===============================================================================" -ForegroundColor Green
Write-Host "GitHub Actions Variables/Secrets for ${GithubRepo}:"
Write-Host "  GCP_PROJECT_ID   = $ProjectId"
Write-Host "  GCP_REGION       = $Region"
Write-Host "  GCP_AR_REPO      = $ArRepo"
Write-Host "  GCP_WIF_PROVIDER = $wifProviderFull"
Write-Host "  GCP_DEPLOYER_SA  = $deployerSa"
Write-Host "==============================================================================="
