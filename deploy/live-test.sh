#!/usr/bin/env bash
# The four live tests, run against the app on this server. Paste on the server:
#   bash ~/ndr-rescue/deploy/live-test.sh
# Every test uses fresh TMS sandbox keys. Nothing here prints a key, a password,
# a phone number or an address. Takes about 10 to 15 minutes.
#
# For test 1 the 300 samples must be on this server first (they are never in git):
# put the pilot pack zip, or its sample_conversations.jsonl, in ~/ndr-rescue/data/
set -uo pipefail
cd "$HOME/ndr-rescue"
get() { grep -m1 "^$1=" .env | cut -d= -f2-; }
DOMAIN="$(get DOMAIN)"
BASE="https://$DOMAIN"
DC="sudo docker compose"
mkdir -p data/live-results
declare -A RESULT

# The container reaches the app through its public HTTPS address, like a visitor.
if ! $DC exec -T app python -c "import urllib.request; urllib.request.urlopen('$BASE/health', timeout=10)" 2>/dev/null; then
  echo "Note: $BASE can't be reached from inside the server, so the tests call the app directly."
  BASE="http://127.0.0.1:8000"
fi
echo "Testing $BASE"

echo
echo "== 1. The 300 sample chats, through the live test endpoints"
ZIP="$(ls data/*.zip 2>/dev/null | head -1 || true)"
if [ -f data/sample_conversations.jsonl ]; then
  SAMPLES=/data/sample_conversations.jsonl
elif [ -n "$ZIP" ]; then
  # Take only the sample chats out of the zip, into a temporary file inside the app.
  $DC exec -T app python -c "
import zipfile, sys
z = zipfile.ZipFile('/data/' + sys.argv[1])
name = next(n for n in z.namelist() if n.endswith('sample_conversations.jsonl'))
open('/tmp/samples.jsonl', 'wb').write(z.read(name))" "$(basename "$ZIP")"
  SAMPLES=/tmp/samples.jsonl
else
  SAMPLES=""
fi
if [ -n "$SAMPLES" ]; then
  if $DC exec -T app python -m scripts.run_samples "$SAMPLES" --base "$BASE" \
       --out /data/live-results/samples.md | grep -E "^# |^\| |MISS|crash"; then :; fi
  head -1 data/live-results/samples.md | grep -q "300/300" && RESULT[1]=PASS || RESULT[1]=FAIL
else
  echo "Skipped: put the pilot pack zip (or sample_conversations.jsonl) in ~/ndr-rescue/data/ and run again."
  RESULT[1]=SKIPPED
fi

echo
echo "== 1b. Our own 35 messier chats"
$DC exec -T app python -m scripts.run_samples tests/data/messy_chats.jsonl --base "$BASE" \
  --title "Our own messier chats" --out /data/live-results/messy.md | grep -E "^# |MISS|crash"
head -1 data/live-results/messy.md | grep -q "35/35" && RESULT[1b]=PASS || RESULT[1b]=FAIL

echo
echo "== 2. 30 chats at the same time on one TMS key"
$DC exec -T app python -m scripts.live_load --base "$BASE" | tee data/live-results/load.txt
grep -q "^PASS" data/live-results/load.txt && RESULT[2]=PASS || RESULT[2]=FAIL

echo
echo "== 3. A restart in the middle of a write"
bash deploy/restart-test.sh | tee data/live-results/restart.txt
grep -q "^PASS" data/live-results/restart.txt && RESULT[3]=PASS || RESULT[3]=FAIL

echo
echo "== 4. One masked message to Gemini"
bash deploy/check-gemini.sh | tee data/live-results/gemini.txt
grep -q "^PASS" data/live-results/gemini.txt && RESULT[4]=PASS || RESULT[4]=FAIL

echo
echo "================ Summary ================"
echo "1.  300 samples on the live app:        ${RESULT[1]}"
echo "1b. Our 35 chats on the live app:       ${RESULT[1b]}"
echo "2.  30 chats at once, one key:          ${RESULT[2]}"
echo "3.  Restart mid-write, one booking:     ${RESULT[3]}"
echo "4.  Gemini answered a masked message:   ${RESULT[4]}"
echo "Full results: ~/ndr-rescue/data/live-results/ (not in git)"
