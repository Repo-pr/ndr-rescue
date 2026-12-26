#!/usr/bin/env bash
# One-time setup on a fresh Ubuntu 24.04 server. Paste on the server:
#   curl -fsSL https://raw.githubusercontent.com/Repo-pr/ndr-rescue/main/deploy/setup.sh | DOMAIN=<your-domain> bash
# It asks for the console password and the Gemini key ON THE SERVER, hidden as you type.
# Run it again any time: it keeps an existing .env and just rebuilds.
set -euo pipefail

REPO=https://github.com/Repo-pr/ndr-rescue.git
DIR="$HOME/ndr-rescue"
TMS=https://d2fx6o52qv8n2b.cloudfront.net
# Only these characters, so Docker reads the value exactly as typed.
SAFE='^[A-Za-z0-9._@!%+=-]+$'

echo "== 1/7 Installing Docker"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose-v2 git curl openssl sqlite3 >/dev/null
sudo systemctl enable --now docker >/dev/null

echo "== 2/7 Adding 1 GB of swap (the server has little memory)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== 3/7 Getting the code"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull -q --ff-only
elif ! git clone -q "$REPO" "$DIR"; then
  echo "Could not download the code. Is the GitHub repo public?"; exit 1
fi
cd "$DIR"
mkdir -p data && sudo chown 1000:1000 data   # the app runs as uid 1000 inside the container

echo "== 4/7 Writing .env (secrets stay on this server)"
if [ ! -f .env ]; then
  if [ -z "${DOMAIN:-}" ]; then read -rp "Domain (for example ndr.example.com): " DOMAIN </dev/tty; fi
  while true; do
    read -rsp "Choose a console password (10+ characters: letters, digits, . _ @ ! % + = -): " ADMIN_PASSWORD </dev/tty; echo
    read -rsp "Type it again: " AGAIN </dev/tty; echo
    if [ "$ADMIN_PASSWORD" != "$AGAIN" ]; then echo "They don't match. Try again."; continue; fi
    if [ ${#ADMIN_PASSWORD} -lt 10 ] || ! [[ "$ADMIN_PASSWORD" =~ $SAFE ]]; then echo "Too short or has other characters. Try again."; continue; fi
    break
  done
  while true; do
    read -rsp "Gemini API key (press Enter to skip; the app works without it): " GEMINI_API_KEY </dev/tty; echo
    if [ -z "$GEMINI_API_KEY" ] || [[ "$GEMINI_API_KEY" =~ $SAFE ]]; then break; fi
    echo "That doesn't look like a Gemini key. Try again."
  done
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
# Sandbox customers can't reply, so we record every NDR but message nobody
# by ourselves (it would only fill the desk's queue). Use "Try a demo chat".
CONTACT_PER_RUN=0
ENV
  unset ADMIN_PASSWORD AGAIN GEMINI_API_KEY
fi
# Read only the values this script needs (never print them).
get() { grep -m1 "^$1=" .env | cut -d= -f2-; }
DOMAIN=$(get DOMAIN); TMS_API_KEY=$(get TMS_API_KEY); WEBHOOK_TOKEN=$(get WEBHOOK_TOKEN)

echo "== 5/7 Building and starting the app and HTTPS (a few minutes the first time)"
git rev-parse --short HEAD > app/VERSION        # /health and the home page show which commit is live
sudo docker compose up -d --build

echo "== 6/7 Daily database backup at 3:15 AM (keeps 7 days)"
( crontab -l 2>/dev/null | grep -v ndr-backup || true
  echo "15 3 * * * sqlite3 $DIR/data/ndr.db \".backup $DIR/data/backup-\$(date +\\%a).db\" # ndr-backup" ) | crontab -

echo "== 7/7 Waiting for HTTPS on https://$DOMAIN (up to 3 minutes)"
for _ in $(seq 1 36); do
  if curl -fsS -m 5 "https://$DOMAIN/health" >/dev/null 2>&1; then
    curl -fsS -X POST "$TMS/v1/webhooks" -H "Authorization: Bearer $TMS_API_KEY" -H 'Content-Type: application/json' \
      -d "{\"url\":\"https://$DOMAIN/api/tms/webhook/$WEBHOOK_TOKEN\"}" >/dev/null && echo "TMS webhook registered"
    echo; echo "LIVE: https://$DOMAIN/console"; exit 0
  fi
  sleep 5
done
echo "Not answering on HTTPS yet. Run:  bash ~/ndr-rescue/deploy/check.sh"; exit 1
