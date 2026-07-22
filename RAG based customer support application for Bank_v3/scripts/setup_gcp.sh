#!/usr/bin/env bash
# scripts/setup_gcp.sh
# One-time GCP project bootstrap before running Terraform
# Usage: bash scripts/setup_gcp.sh <PROJECT_ID> <REGION>

set -euo pipefail

PROJECT_ID="${1:?Usage: $0 <project-id> <region>}"
REGION="${2:-asia-south1}"
TF_BUCKET="${PROJECT_ID}-bankrag-tfstate"
SA_NAME="bankrag-cicd-sa"

echo "═══════════════════════════════════════════════════"
echo "  BankRAG v3 — GCP Bootstrap"
echo "  Project : $PROJECT_ID"
echo "  Region  : $REGION"
echo "═══════════════════════════════════════════════════"

gcloud config set project "$PROJECT_ID"

# Enable required APIs
echo "Enabling APIs..."
gcloud services enable \
    container.googleapis.com \
    artifactregistry.googleapis.com \
    secretmanager.googleapis.com \
    compute.googleapis.com \
    iam.googleapis.com \
    cloudresourcemanager.googleapis.com \
    storage.googleapis.com

# Create Terraform state bucket
echo "Creating Terraform state bucket: $TF_BUCKET"
gcloud storage buckets create "gs://${TF_BUCKET}" \
    --location="$REGION" \
    --uniform-bucket-level-access || echo "Bucket already exists"

gcloud storage buckets update "gs://${TF_BUCKET}" --versioning

# Create CI/CD Service Account
echo "Creating CI/CD service account..."
gcloud iam service-accounts create "$SA_NAME" \
    --display-name="BankRAG CI/CD Service Account" || true

SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

# Grant required roles
for ROLE in \
    "roles/container.developer" \
    "roles/artifactregistry.writer" \
    "roles/secretmanager.secretAccessor" \
    "roles/storage.admin" \
    "roles/iam.serviceAccountUser"; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:${SA_EMAIL}" \
        --role="$ROLE" --quiet
done

# Create and download key for GitHub Actions
echo "Creating SA key for GitHub Actions..."
gcloud iam service-accounts keys create /tmp/bankrag-sa-key.json \
    --iam-account="$SA_EMAIL"

echo ""
echo "═══════════════════════════════════════════════════"
echo "  Bootstrap complete!"
echo ""
echo "  Add these secrets to GitHub → Settings → Secrets:"
echo "    GCP_PROJECT_ID  = $PROJECT_ID"
echo "    GCP_REGION      = $REGION"
echo "    TF_STATE_BUCKET = $TF_BUCKET"
echo "    GKE_CLUSTER_DEV = bankrag-dev"
echo "    GKE_CLUSTER_PROD= bankrag-prod"
echo "    GCP_SA_KEY      = (base64 of /tmp/bankrag-sa-key.json)"
echo ""
echo "  Run: cat /tmp/bankrag-sa-key.json | base64 -w0"
echo "═══════════════════════════════════════════════════"
