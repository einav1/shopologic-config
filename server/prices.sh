#!/bin/bash
# הורדת מחירי הרשתות ועדכון האפליקציה (רץ כל לילה ב-03:37 שעון ישראל)
set -e
export PYTHONUTF8=1 PRICE_STORES=${PRICE_STORES:-25}
T=$(cat ~/.shopo_token)
cd /opt/shopologic
if [ ! -d app ]; then
  git clone -q --filter=blob:none --sparse "https://x-access-token:$T@github.com/einav1/rega-lifnei.git" app
  (cd app && git sparse-checkout set scripts/prices assets)
fi
cd app && git remote set-url origin "https://x-access-token:$T@github.com/einav1/rega-lifnei.git" && git pull -q --rebase
python3 scripts/prices/build_prices.py
git add assets/prices.json assets/products.json assets/chain-prices.json assets/private-label.json
if git diff --cached --quiet; then echo "$(date) no change"; exit 0; fi
git -c user.name=prices-bot -c user.email=prices-bot@users.noreply.github.com commit -q -m "Update estimated prices from price-transparency files"
for i in 1 2 3; do git pull -q --rebase && git push -q && break; sleep 5; done
echo "$(date) pushed"
