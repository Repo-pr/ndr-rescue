"""Try the yes and opt-out fixes on a running site, through the two test endpoints.

python3 -I scripts/live_fix_check.py https://ndr.priyanshuraj.xyz

Each case gets its own parcel on a fresh sandbox key, so it never touches
anyone else's data. After the chat, the parcel is read back from the TMS:
was it opted out, and how many bookings or returns were written. Prints no
key, phone number or address."""
import itertools
import json
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config                                     # noqa: E402
from app.tms import TMS, create_tenant                     # noqa: E402

# (language opening, messages, expect) where expect is "opt_out", "no_opt_out", "booked", "not_booked"
CASES = [
    ("en", ["tomorrow evening", "who said yes"], "not_booked"),
    ("en", ["tomorrow evening", "yes if my husband agrees"], "not_booked"),
    ("hi", ["कल शाम", "हाँ देखता हूँ"], "not_booked"),
    ("hi", ["कल शाम", "अभी हाँ मत समझो"], "not_booked"),
    ("ta", ["நாளை மாலை", "சரி, நான் பார்க்கிறேன்"], "not_booked"),
    ("hi", ["kal shaam", "haan dekhte hain"], "not_booked"),
    ("en", ["tomorrow evening", "yes"], "booked"),
    ("hi", ["कल शाम", "हाँ जी, ठीक है"], "booked"),
    ("ta", ["நாளை மாலை", "சரி சரி"], "booked"),
    ("hi", ["kal shaam", "haan koi dikkat nahi"], "booked"),
    ("hi", ["वापस मत भेजो"], "no_opt_out"),
    ("hi", ["कल मत भेजो, परसों भेजो"], "no_opt_out"),
    ("ta", ["திருப்பி அனுப்பாதீங்க"], "no_opt_out"),
    ("ta", ["thiruppi anuppadheenga"], "no_opt_out"),
    ("en", ["don't send it back"], "no_opt_out"),
    ("en", ["don't send the same delivery boy"], "no_opt_out"),
    ("hi", ["वही लड़का मत भेजो"], "no_opt_out"),
    ("en", ["STOP"], "opt_out"),
    ("hi", ["मैसेज मत भेजो"], "opt_out"),
    ("hi", ["contact mat karo"], "opt_out"),
    ("ta", ["என்னை தொடர்பு கொள்ளாதீர்கள்"], "opt_out"),
    ("hi", ["stop bhejna band karo"], "opt_out"),
]
KEYS = 6


def post(base, path, body):
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def run(base):
    clients = [TMS(config.TMS_BASE_URL, create_tenant(config.TMS_BASE_URL, f"ndr-fixcheck-{i}")) for i in range(KEYS)]
    awbs = [[n["awb"] for n in itertools.islice(c.iter_ndrs(), len(CASES))] for c in clients]
    results, lock = [], threading.Lock()

    def worker(i):
        for j, (lang, texts, expect) in enumerate(CASES[i::KEYS]):
            client, awb = clients[i], awbs[i][j]
            start = post(base, "/api/eval/conversations", {"awb": awb, "tms_api_key": client.key})
            for t in texts:
                post(base, f"/api/eval/conversations/{start['conversation_id']}/messages", {"text": t})
            ship = client.shipment(awb).body or {}
            events = [e["event"] for e in ship.get("timeline", [])]
            got = {"opt_out": bool(ship.get("opted_out")),
                   "booked": events.count("REATTEMPT_SCHEDULED"), "returns": events.count("RTO_REQUESTED")}
            ok = {"opt_out": got["opt_out"], "no_opt_out": not got["opt_out"],
                  "booked": got["booked"] == 1, "not_booked": got["booked"] == 0 and got["returns"] == 0}[expect]
            with lock:
                results.append((ok, expect, texts[-1], got))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(KEYS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    passed = sum(1 for r in results if r[0])
    print(f"{passed}/{len(results)} as expected on {base} at {time.strftime('%Y-%m-%d %H:%M %Z')}")
    for ok, expect, text, got in results:
        print(("ok  " if ok else "MISS"), expect.ljust(10), text, got)
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if run(sys.argv[1]) else 1)
