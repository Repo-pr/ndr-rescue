#!/usr/bin/env bash
# Set or change the judge login (look around and try demo chats, no settings). Paste on the server:
#   bash ~/ndr-rescue/deploy/set-judge-password.sh
# It asks for the password, hidden as you type, and never prints it.
set -euo pipefail
cd "$HOME/ndr-rescue"
SAFE='^[A-Za-z0-9._@!%+=-]{10,}$'
while true; do
  read -rsp "Judge password (10+ characters: letters, digits, . _ @ ! % + = -): " P </dev/tty; echo
  read -rsp "Type it again: " P2 </dev/tty; echo
  [ "$P" = "$P2" ] && [[ "$P" =~ $SAFE ]] && break
  echo "They don't match, or it's too short or has other characters. Try again."
done
if [ "$P" = "$(grep -m1 '^ADMIN_PASSWORD=' .env | cut -d= -f2-)" ]; then echo "Use a different password from the console's own."; exit 1; fi
if grep -q '^JUDGE_PASSWORD=' .env; then sed -i "s|^JUDGE_PASSWORD=.*|JUDGE_PASSWORD=$P|" .env; else echo "JUDGE_PASSWORD=$P" >> .env; fi
unset P P2
sudo docker compose up -d --force-recreate app
echo "Saved. Judges log in at the console with this password."
