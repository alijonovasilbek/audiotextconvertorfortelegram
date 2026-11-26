#!/usr/bin/env bash
# Serverda (Ubuntu) bir marta ishga tushiriladi: sudo bash ~/voice2text/deploy/setup.sh
set -euo pipefail

APP_USER="${SUDO_USER:-ubuntu}"
APP_DIR="/home/${APP_USER}/voice2text"

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip

cd "$APP_DIR"
sudo -u "$APP_USER" python3 -m venv .venv
sudo -u "$APP_USER" .venv/bin/pip install -q --upgrade pip
sudo -u "$APP_USER" .venv/bin/pip install -q -r requirements.txt

# Maxfiy fayllar faqat egasiga o'qiladigan bo'lsin
chmod 600 .env transcriber.session 2>/dev/null || true

cat > /etc/systemd/system/voice2text.service <<EOF
[Unit]
Description=Telegram voice to text userbot
After=network-online.target
Wants=network-online.target

[Service]
User=${APP_USER}
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/python transcriber.py
Restart=always
RestartSec=10
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now voice2text
sleep 5
systemctl --no-pager status voice2text | head -n 15
journalctl -u voice2text -n 20 --no-pager
