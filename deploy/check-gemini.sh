#!/usr/bin/env bash
# Send one masked test message to Gemini with the key in .env. Paste on the server:
#   bash ~/ndr-rescue/deploy/check-gemini.sh
# Shows what was sent (digits turned into #, the name removed) and the answer. Never prints the key.
set -euo pipefail
cd "$HOME/ndr-rescue"
sudo docker compose exec -T app python -m app.selfcheck gemini
