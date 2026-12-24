#!/usr/bin/env bash
# שלב 1: ניסיון. מקים את המשימה בתל אביב ומריץ פעם אחת בלי לשמור כלום.
set -euo pipefail
cd "$(dirname "$0")"
PROJECT=$(gcloud config get-value project 2>/dev/null)
[ -n "$PROJECT" ] || { echo "לא נבחר פרויקט. קודם: gcloud config set project <מזהה הפרויקט>"; exit 1; }
REGION=me-west1; SA=prices-job@$PROJECT.iam.gserviceaccount.com
echo "פרויקט: $PROJECT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com
# חשבון נפרד למשימה, בלי הרשאות לשאר הפרויקט (גם לא לגיבוי)
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || { gcloud iam service-accounts create prices-job --display-name="Prices job"; sleep 10; }
gcloud run jobs deploy prices --source . --region "$REGION" --service-account "$SA" \
  --cpu 1 --memory 2Gi --max-retries 0 --task-timeout 60m --clear-env-vars --clear-secrets
gcloud run jobs execute prices --region "$REGION" --wait || true
echo; echo "=== תוצאה ==="; sleep 15
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="prices"' --freshness=70m --limit=200 --order=asc --format='value(textPayload)' | grep -E '✅|❌|סיכום|ניסיון|חסר|לא הצלחנו' || echo "אין עדיין פלט. לנסות שוב בעוד דקה."
