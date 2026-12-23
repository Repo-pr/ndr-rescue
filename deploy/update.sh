#!/usr/bin/env bash
# Pull the newest code and restart. Paste on the server:  bash ~/ndr-rescue/deploy/update.sh
set -euo pipefail
cd "$HOME/ndr-rescue"
git pull --ff-only
sudo docker compose up -d --build
sleep 5
. ./.env
curl -fsS "https://$DOMAIN/health" && echo " updated"
