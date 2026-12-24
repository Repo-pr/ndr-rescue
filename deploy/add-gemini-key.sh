#!/usr/bin/env bash
# Add or change the Gemini key after setup. Paste on the server:
#   bash ~/ndr-rescue/deploy/add-gemini-key.sh
# It asks for the key, hidden as you type, and never prints it.
set -euo pipefail
cd "$HOME/ndr-rescue"
read -rsp "Gemini API key: " KEY </dev/tty; echo
[[ "$KEY" =~ ^[A-Za-z0-9._@!%+=-]+$ ]] || { echo "That doesn't look like a Gemini key. Nothing changed."; exit 1; }
if grep -q '^GEMINI_API_KEY=' .env; then sed -i "s|^GEMINI_API_KEY=.*|GEMINI_API_KEY=$KEY|" .env; else echo "GEMINI_API_KEY=$KEY" >> .env; fi
unset KEY
sudo docker compose up -d --force-recreate app
echo "Saved. Now run:  bash ~/ndr-rescue/deploy/check-gemini.sh"
