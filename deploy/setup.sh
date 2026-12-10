#!/usr/bin/env bash
# One-shot setup on a fresh Ubuntu VM. Run from the repo folder:
#     sudo bash deploy/setup.sh
# Optional: DOMAIN=api.example.com sudo -E bash deploy/setup.sh   (otherwise <ip>.sslip.io is used)
# Needs ports 80 and 443 open to the internet (for the HTTPS certificate).
set -euo pipefail
APP_DIR="$(pwd)"

apt-get update -y
apt-get install -y python3-venv python3-pip curl gnupg debian-keyring debian-archive-keyring apt-transport-https

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

touch .env && chmod 600 .env   # put GEMINI_API_KEY=... here (never commit it)

cat > /etc/systemd/system/nightwatch.service <<EOF
[Unit]
Description=Night Watch API
After=network.target

[Service]
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
ExecStart=${APP_DIR}/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --timeout-keep-alive 30
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now nightwatch

# Caddy = automatic HTTPS in front of the app
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y
  apt-get install -y caddy
fi
IP="$(curl -s https://api.ipify.org)"
DOMAIN="${DOMAIN:-$(echo "$IP" | tr . -).sslip.io}"
cat > /etc/caddy/Caddyfile <<EOF
${DOMAIN} {
    reverse_proxy 127.0.0.1:8000
}
EOF
systemctl restart caddy
sleep 5
echo
echo "Base URL: https://${DOMAIN}"
echo "Test it:  curl https://${DOMAIN}/health"
