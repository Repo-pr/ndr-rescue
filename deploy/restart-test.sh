#!/usr/bin/env bash
# Prove "never books twice" across a restart. Paste on the server:
#   bash ~/ndr-rescue/deploy/restart-test.sh
# Uses two new demo parcels in the TMS sandbox. Prints no secrets.
set -euo pipefail
cd "$HOME/ndr-rescue"
echo "== Leaving two writes half done (one saved but not sent, one sent with its reply lost)"
sudo docker compose exec -T app python -m app.selfcheck restart-prepare
echo "== Restarting the app in the middle of those writes"
sudo docker compose restart app
sleep 10
echo "== After the restart: counting bookings in the TMS"
sudo docker compose exec -T app python -m app.selfcheck restart-verify
