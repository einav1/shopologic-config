#!/bin/bash
# התקנת השרת של שופולוגית על Oracle Cloud (Ubuntu, ARM). מריצים פעם אחת:  bash setup.sh
set -e
echo "== 1/6 עדכון ותוכנות"
sudo apt-get update -qq && sudo apt-get install -y -qq git cmake build-essential python3 python3-requests curl debian-keyring debian-archive-keyring apt-transport-https >/dev/null
sudo mkdir -p /opt/shopologic && sudo chown "$USER" /opt/shopologic && cp ask_api.py faq_ids.json prices.sh /opt/shopologic/ && chmod +x /opt/shopologic/prices.sh

echo "== 2/6 llama.cpp (מנוע המודל) – כ-10 דקות"
cd /opt/shopologic
[ -d llama.cpp ] || git clone -q --depth 1 https://github.com/ggml-org/llama.cpp
cmake -S llama.cpp -B llama.cpp/build -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build llama.cpp/build --target llama-server -j4 >/dev/null

echo "== 3/6 המודל"
if [ ! -f model.gguf ]; then
  read -rp "קישור להורדת המודל (Enter = המודל הבסיסי של Dicta-LM): " URL
  URL=${URL:-https://huggingface.co/EMD123/DictaLM-3.0-1.7B-Instruct-Q4_K_M-GGUF/resolve/main/dictalm-3.0-1.7b-instruct-q4_k_m.gguf}
  curl -L --fail -o model.gguf "$URL"
fi

echo "== 4/6 שירותים שרצים תמיד"
sudo tee /etc/systemd/system/shopo-llm.service >/dev/null <<UNIT
[Unit]
Description=Shopologic model
After=network.target
[Service]
ExecStart=/opt/shopologic/llama.cpp/build/bin/llama-server -m /opt/shopologic/model.gguf --host 127.0.0.1 --port 8081 -c 2048 -t 4 --parallel 2 --jinja --log-disable
Restart=always
User=$USER
[Install]
WantedBy=multi-user.target
UNIT
sudo tee /etc/systemd/system/shopo-ask.service >/dev/null <<UNIT
[Unit]
Description=Shopologic ask API
After=shopo-llm.service
[Service]
ExecStart=/usr/bin/python3 /opt/shopologic/ask_api.py
Restart=always
User=$USER
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload && sudo systemctl enable --now shopo-llm shopo-ask

echo "== 5/6 HTTPS (Caddy) ופתיחת פורטים"
IP=$(curl -s https://api.ipify.org); HOST="$(echo "$IP" | tr . -).sslip.io"
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
sudo apt-get update -qq && sudo apt-get install -y -qq caddy >/dev/null
printf '%s {\n  reverse_proxy 127.0.0.1:8080\n  log {\n    output discard\n  }\n}\n' "$HOST" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save >/dev/null 2>&1 || true
sudo systemctl restart caddy

echo "== 6/6 מחירי הרשתות כל לילה"
if [ ! -f ~/.shopo_token ]; then
  echo "מדביקים את הטוקן של GitHub (לא יוצג על המסך), ואז Enter:"; read -rs T; echo "$T" > ~/.shopo_token; chmod 600 ~/.shopo_token; unset T
fi
( crontab -l 2>/dev/null | grep -v prices.sh; echo "37 1 * * * /opt/shopologic/prices.sh >> /opt/shopologic/prices.log 2>&1" ) | crontab -
echo
echo "סיום! הכתובת של השרת: https://$HOST"
echo "בדיקה: curl https://$HOST/health"
