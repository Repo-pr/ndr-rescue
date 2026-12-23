#!/usr/bin/env bash
# One-time setup on a fresh Ubuntu 24.04 server. Paste this one line on the server:
#   curl -fsSL https://raw.githubusercontent.com/Repo-pr/ndr-rescue/main/deploy/setup.sh | bash
# It asks for your console password and (optionally) your Gemini key. It never prints them.
set -euo pipefail

REPO=https://github.com/Repo-pr/ndr-rescue.git
DIR="$HOME/ndr-rescue"
TMS=https://d2fx6o52qv8n2b.cloudfront.net

echo "== 1/6 Installing Docker"
sudo apt-get update -qq
sudo apt-get install -y -qq docker.io docker-compose-v2 git curl openssl sqlite3 >/dev/null
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

echo "== 2/6 Adding 1 GB of swap (the server has little memory)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== 3/6 Getting the code"
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull --ff-only; else git clone -q "$REPO" "$DIR"; fi
cd "$DIR"
mkdir -p data && sudo chown 1000:1000 data   # the app runs as uid 1000 inside the container

echo "== 4/6 Writing .env (secrets stay on this server)"
if [ ! -f .env ]; then
  read -rp "Domain [ndr.priyanshuraj.xyz]: " DOMAIN </dev/tty
  DOMAIN=${DOMAIN:-ndr.priyanshuraj.xyz}
  read -rsp "Choose a console password: " ADMIN_PASSWORD </dev/tty; echo
  read -rsp "Gemini API key (Enter to skip): " GEMINI_API_KEY </dev/tty; echo
  # Our own TMS sandbox key, made here so it never passes through a chat.
  TMS_API_KEY=$(curl -fsS -X POST "$TMS/v1/sandbox/tenants" -H 'Content-Type: application/json' \
      -d '{"name":"ndr-rescue-live"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["api_key"])')
  umask 077
  cat > .env <<ENV
DOMAIN=$DOMAIN
TMS_BASE_URL=$TMS
TMS_API_KEY=$TMS_API_KEY
ADMIN_PASSWORD=$ADMIN_PASSWORD
SESSION_SECRET=$(openssl rand -hex 32)
WEBHOOK_TOKEN=$(openssl rand -hex 24)
GEMINI_API_KEY=$GEMINI_API_KEY
ENABLE_EVAL_HOOKS=1
ENV
fi
set -a; . ./.env; set +a

echo "== 5/6 Starting the app and HTTPS"
sudo docker compose up -d --build

echo "== 6/6 Daily database backup (keeps 7 days) and webhook"
( crontab -l 2>/dev/null | grep -v ndr-backup;
  echo "15 3 * * * sqlite3 $DIR/data/ndr.db \".backup $DIR/data/backup-\$(date +\\%a).db\" # ndr-backup" ) | crontab -
for i in $(seq 1 30); do
  if curl -fsS "https://$DOMAIN/health" >/dev/null 2>&1; then break; fi; sleep 5
done
curl -fsS -X POST "$TMS/v1/webhooks" -H "Authorization: Bearer $TMS_API_KEY" -H 'Content-Type: application/json' \
  -d "{\"url\":\"https://$DOMAIN/api/tms/webhook/$WEBHOOK_TOKEN\"}" >/dev/null && echo "webhook registered"
curl -fsS "https://$DOMAIN/health" && echo && echo "Live at https://$DOMAIN"
