#!/usr/bin/env bash
# Is it working? Paste on the server:  bash ~/ndr-rescue/deploy/check.sh
# Prints no password or key.
cd "$HOME/ndr-rescue" || exit 1
DOMAIN=$(grep -m1 '^DOMAIN=' .env | cut -d= -f2-)
ok() { echo "OK    $1"; }
bad() { echo "FAIL  $1"; }

sudo docker compose ps --format '{{.Service}}: {{.State}} {{.Health}}'
curl -fsS -m 10 "https://$DOMAIN/health" >/dev/null && ok "HTTPS: https://$DOMAIN/health" || bad "HTTPS on $DOMAIN"
code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "https://$DOMAIN/console")
[ "$code" = 200 ] && ok "console page" || bad "console page ($code)"
code=$(curl -s -o /dev/null -w '%{http_code}' -m 30 -X POST "https://$DOMAIN/api/eval/conversations" \
  -H 'Content-Type: application/json' -d '{"awb":"NO-SUCH-PARCEL","tms_api_key":"check"}')
[ "$code" = 404 ] || [ "$code" = 503 ] && ok "test hook answers ($code for an unknown parcel)" || bad "test hook ($code)"
[ -s data/ndr.db ] && ok "database on disk: $(du -h data/ndr.db | cut -f1)" || bad "no database file yet"
echo "--- last app log lines"
sudo docker compose logs --tail 15 app 2>&1 | tail -15
