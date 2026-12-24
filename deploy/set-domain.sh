#!/usr/bin/env bash
# Move the app to another address, for example once ndr.priyanshuraj.xyz points here:
#   bash ~/ndr-rescue/deploy/set-domain.sh ndr.priyanshuraj.xyz
set -euo pipefail
NEW=${1:?Give the new domain, for example: ndr.priyanshuraj.xyz}
cd "$HOME/ndr-rescue"
sed -i "s/^DOMAIN=.*/DOMAIN=$NEW/" .env
sudo docker compose up -d --force-recreate caddy
get() { grep -m1 "^$1=" .env | cut -d= -f2-; }
for _ in $(seq 1 36); do
  if curl -fsS -m 5 "https://$NEW/health" >/dev/null 2>&1; then
    curl -fsS -X POST "$(get TMS_BASE_URL)/v1/webhooks" -H "Authorization: Bearer $(get TMS_API_KEY)" \
      -H 'Content-Type: application/json' -d "{\"url\":\"https://$NEW/api/tms/webhook/$(get WEBHOOK_TOKEN)\"}" >/dev/null \
      && echo "TMS webhook moved"
    echo "LIVE: https://$NEW/console"; exit 0
  fi
  sleep 5
done
echo "No HTTPS on $NEW yet. Check its DNS A record points to this server, then run this again."; exit 1
