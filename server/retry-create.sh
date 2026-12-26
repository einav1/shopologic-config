#!/bin/bash
# מנסה ליצור את שרת שופולוגית (Ampere, חינמי) עד שמתפנה מקום, ואז מחבר את הכתובת הקבועה.
# מריצים ב-Cloud Shell:  bash retry-create.sh
# רק Always Free (VM.Standard.A1.Flex). לא יוצר שום משאב בתשלום.
set -u
T=$OCI_TENANCY
AD=$(oci iam availability-domain list -c "$T" --query 'data[0].name' --raw-output)
SUBNET=$(oci network subnet list -c "$T" --all --query "data[?\"lifecycle-state\"=='AVAILABLE'] | [0].id" --raw-output)
IMG=$(oci compute image list -c "$T" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output)
KEY=~/.ssh/id_rsa.pub
RIP=$(oci network public-ip list -c "$T" --scope REGION --lifetime RESERVED --query 'data[0].id' --raw-output)
echo "AD=$AD"; echo "subnet=$SUBNET"; echo "image=$IMG"; echo "reserved ip=$RIP"
[ -n "$SUBNET" ] && [ -n "$IMG" ] && [ -f "$KEY" ] || { echo "חסר משהו (subnet / image / מפתח). עוצר."; exit 1; }
# המכסה החינמית היום: 2 מעבדים ו-12GB בסך הכול. לא לעבור אותה (בחשבון בתשלום זה יחויב)
SIZES=("2 12" "1 6")
n=0
while true; do
  n=$((n+1))
  for s in "${SIZES[@]}"; do
    set -- $s
    echo "$(date +%H:%M) ניסיון $n: $1 מעבדים, $2GB"
    OUT=$(oci --no-retry compute instance launch -c "$T" --availability-domain "$AD" --display-name shopologic \
      --shape VM.Standard.A1.Flex --shape-config "{\"ocpus\":$1,\"memoryInGBs\":$2}" \
      --image-id "$IMG" --subnet-id "$SUBNET" --assign-public-ip false \
      --ssh-authorized-keys-file "$KEY" --wait-for-state RUNNING --max-wait-seconds 900 2>&1)
    if echo "$OUT" | grep -q '"lifecycle-state": "RUNNING"'; then
      ID=$(echo "$OUT" | grep -m1 '"id": "ocid1.instance' | sed 's/.*"\(ocid1[^"]*\)".*/\1/')
      echo "נוצר! $1 מעבדים, $2GB"
      VNIC=$(oci compute vnic-attachment list -c "$T" --instance-id "$ID" --query 'data[0]."vnic-id"' --raw-output)
      PIP=$(oci network private-ip list --vnic-id "$VNIC" --query 'data[0].id' --raw-output)
      [ -n "$RIP" ] && oci network public-ip update --public-ip-id "$RIP" --private-ip-id "$PIP" >/dev/null && echo "הכתובת הקבועה חוברה."
      echo "סיום. כתבי ל-Claude: השרת נוצר."
      exit 0
    fi
    if echo "$OUT" | grep -q '"status": 429'; then echo "  יותר מדי בקשות – ממתין 15 דקות"; sleep 900; continue; fi
    echo "$OUT" | grep -qi 'capacity' && echo "  אין מקום" || { echo "$OUT" | tail -5; }
    sleep 300
  done
  sleep 60   # בין סבבים
done
