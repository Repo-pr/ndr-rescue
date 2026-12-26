#!/usr/bin/env bash
# Pull the newest code and restart. Paste on the server:  bash ~/ndr-rescue/deploy/update.sh
# The database and .env stay as they are.
set -euo pipefail
cd "$HOME/ndr-rescue"
git pull -q --ff-only
git rev-parse --short HEAD > app/VERSION        # /health and the home page show which commit is live
sudo docker compose up -d --build
DOMAIN=$(grep -m1 '^DOMAIN=' .env | cut -d= -f2-)
for _ in $(seq 1 24); do
  curl -fsS -m 5 "https://$DOMAIN/health" >/dev/null 2>&1 && { echo "Updated to $(git log --oneline -1) and live"; exit 0; }
  sleep 5
done
echo "Not answering yet. Run:  bash ~/ndr-rescue/deploy/check.sh"; exit 1
