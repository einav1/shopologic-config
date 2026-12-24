#!/usr/bin/env bash
# שלב 2: הפעלה קבועה. רק אחרי שהניסיון הצליח. שומר את המפתח של GitHub בכספת ומתזמן כל לילה ב-02:40.
set -euo pipefail
PROJECT=$(gcloud config get-value project 2>/dev/null)
REGION=me-west1; SA=prices-job@$PROJECT.iam.gserviceaccount.com
read -rsp "להדביק את המפתח של GitHub (לא יוצג על המסך) וללחוץ Enter: " TOKEN; echo
[ -n "$TOKEN" ] || { echo "לא הודבק מפתח"; exit 1; }
gcloud secrets describe prices-github-token >/dev/null 2>&1 || gcloud secrets create prices-github-token --replication-policy=automatic
printf %s "$TOKEN" | gcloud secrets versions add prices-github-token --data-file=-
unset TOKEN
gcloud secrets add-iam-policy-binding prices-github-token --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor >/dev/null
gcloud run jobs update prices --region "$REGION" --remove-env-vars DRY_RUN --set-secrets GITHUB_TOKEN=prices-github-token:latest
gcloud run jobs add-iam-policy-binding prices --region "$REGION" --member="serviceAccount:$SA" --role=roles/run.invoker >/dev/null
ARGS=(--location europe-west1 --schedule "40 2 * * *" --time-zone "Asia/Jerusalem" --http-method POST
  --uri "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/prices:run" --oauth-service-account-email "$SA")
if gcloud scheduler jobs describe prices-nightly --location europe-west1 >/dev/null 2>&1; then gcloud scheduler jobs update http prices-nightly "${ARGS[@]}"; else gcloud scheduler jobs create http prices-nightly "${ARGS[@]}"; fi
echo "מריצים פעם אחת עכשיו, עם שמירה..."
gcloud run jobs execute prices --region "$REGION" --wait && echo "✅ הכול ירד ונשמר" || echo "❌ רשת אחת לפחות נכשלה. הפירוט בעמוד המצב"
echo "עמוד המצב: https://github.com/einav1/shopologic-config/blob/main/STATUS.md"
