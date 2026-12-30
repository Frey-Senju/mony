#!/usr/bin/env bash
# =============================================================================
# Mony — Idempotent GCP Bootstrap (Option A: us-east1 · 100% Free Tier)
# =============================================================================
# Usage:
#   export PROJECT_ID="your-gcp-project-id"
#   export GITHUB_REPO="Frey-Senju/mony"
#   bash infra/cloud-run/setup-gcp.sh
# =============================================================================
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID first (e.g. export PROJECT_ID=mony-prod)}"
REGION="${REGION:-us-east1}"
AR_REPO="${AR_REPO:-mony}"
GITHUB_REPO="${GITHUB_REPO:-Frey-Senju/mony}"
WIF_POOL="${WIF_POOL:-github-actions-pool}"
WIF_PROVIDER="${WIF_PROVIDER:-github-oidc}"

echo "==> [1/6] Enabling required GCP APIs on project ${PROJECT_ID}..."
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  cloudscheduler.googleapis.com \
  cloudbuild.googleapis.com \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  --project="${PROJECT_ID}" --quiet

echo "==> [2/6] Creating Artifact Registry repo (${REGION}/${AR_REPO})..."
if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --location="${REGION}" --project="${PROJECT_ID}" --quiet >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format=docker \
    --location="${REGION}" \
    --description="Mony Cloud Run container images (web + api)" \
    --project="${PROJECT_ID}" --quiet
fi

echo "==> [3/6] Applying Free Tier cleanup policy (keep latest 2 versions <= 0.5 GB)..."
gcloud artifacts repositories set-cleanup-policies "${AR_REPO}" \
  --location="${REGION}" \
  --policy=infra/cloud-run/ar-cleanup-policy.json \
  --project="${PROJECT_ID}" --quiet

echo "==> [4/6] Creating least-privilege Service Accounts..."
for SA in mony-api-sa mony-web-sa mony-deployer-sa; do
  if ! gcloud iam service-accounts describe "${SA}@${PROJECT_ID}.iam.gserviceaccount.com" \
    --project="${PROJECT_ID}" --quiet >/dev/null 2>&1; then
    gcloud iam service-accounts create "${SA}" \
      --display-name="Mony (${SA})" \
      --project="${PROJECT_ID}" --quiet
  fi
done

API_SA="mony-api-sa@${PROJECT_ID}.iam.gserviceaccount.com"
WEB_SA="mony-web-sa@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOYER_SA="mony-deployer-sa@${PROJECT_ID}.iam.gserviceaccount.com"

# API runtime SA: read secrets only
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${API_SA}" \
  --role="roles/secretmanager.secretAccessor" --quiet >/dev/null

# Deployer SA: push images, deploy Cloud Run, actAs runtime SAs
for ROLE in roles/artifactregistry.writer roles/run.admin roles/iam.serviceAccountUser roles/cloudbuild.builds.editor; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${DEPLOYER_SA}" \
    --role="${ROLE}" --quiet >/dev/null
done

echo "==> [5/6] Configuring Workload Identity Federation for GitHub Actions (${GITHUB_REPO})..."
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)' --quiet)"

if ! gcloud iam workload-identity-pools describe "${WIF_POOL}" \
  --location="global" --project="${PROJECT_ID}" --quiet >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "${WIF_POOL}" \
    --location="global" \
    --display-name="GitHub Actions Pool" \
    --project="${PROJECT_ID}" --quiet
fi

if ! gcloud iam workload-identity-pools providers describe "${WIF_PROVIDER}" \
  --location="global" --workload-identity-pool="${WIF_POOL}" \
  --project="${PROJECT_ID}" --quiet >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc "${WIF_PROVIDER}" \
    --location="global" \
    --workload-identity-pool="${WIF_POOL}" \
    --display-name="GitHub OIDC Provider" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository == '${GITHUB_REPO}'" \
    --project="${PROJECT_ID}" --quiet
fi

gcloud iam service-accounts add-iam-policy-binding "${DEPLOYER_SA}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/attribute.repository/${GITHUB_REPO}" \
  --project="${PROJECT_ID}" --quiet >/dev/null

echo "==> [6/6] Ensuring 6 Free Tier Secret Manager containers exist..."
for SECRET_NAME in DATABASE_URL JWT_SECRET ENCRYPTION_KEY CRON_SECRET PLUGGY_CLIENT_SECRET GEMINI_API_KEY; do
  if ! gcloud secrets describe "${SECRET_NAME}" --project="${PROJECT_ID}" --quiet >/dev/null 2>&1; then
    gcloud secrets create "${SECRET_NAME}" \
      --replication-policy="automatic" \
      --project="${PROJECT_ID}" --quiet
  fi
done

WIF_PROVIDER_FULL="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/providers/${WIF_PROVIDER}"

cat <<EOF

===============================================================================
GCP Bootstrap Complete (us-east1 · 100% Free Tier Profile)
===============================================================================
Add these GitHub Repository Variables / Secrets in ${GITHUB_REPO}:
  GCP_PROJECT_ID         = ${PROJECT_ID}
  GCP_REGION             = ${REGION}
  GCP_AR_REPO            = ${AR_REPO}
  GCP_WIF_PROVIDER       = ${WIF_PROVIDER_FULL}
  GCP_DEPLOYER_SA        = ${DEPLOYER_SA}

Next steps:
  1. Populate the 6 secrets in Secret Manager (see infra/cloud-run/README.md).
  2. Set a \$1/month Budget Alert in GCP Billing Console.
  3. Run initial deploy (Onda 3) for mony-api, mony-web, and Cloud Scheduler.
===============================================================================
EOF
