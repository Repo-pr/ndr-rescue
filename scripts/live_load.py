"""30 chats at the same moment on ONE TMS key, against the running app.

    python -m scripts.live_load --base https://your-domain [--chats 30]
    python scripts/live_load.py --base https://your-domain --db ""   (from outside the server)

What it does, step by step:
1. Makes one fresh TMS sandbox key (so no real data is touched) and 30 new
   failed deliveries under it: 24 "not reachable" and 6 "refused".
2. Starts all 30 chats through POST /api/eval/conversations.
3. Waits until all 30 are ready, then every chat sends its answer at the
   same moment ("kal shaam ko aana" or "return kar do"), and then its "haan".
   One key allows only 30 TMS calls a minute, so many writes hit the limit
   and wait: that is the point of the test.
4. Waits until the app has no unsent writes left for this key (up to 10
   minutes), then reads every parcel back from the TMS.
5. PASS only if every parcel has exactly ONE write in its TMS history: one
   booking for each re-attempt, one return for each refusal.

It prints counts only: never the key, names, phone numbers or addresses.
"""
import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("RUN_JOBS", "0")

from app import config                              # noqa: E402
from app.db import Store                            # noqa: E402
from app.tms import TMS, create_tenant              # noqa: E402

KINDS = [("CUSTOMER_NOT_REACHABLE", "kal shaam ko aana", "re-attempt")] * 24 + \
        [("CUSTOMER_REFUSED", "return kar do", "return")] * 6


def post(base, path, body, timeout=180):
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def make_parcels(tms, kinds):
    """Create the failed deliveries one by one, waiting when the key's limit is hit."""
    awbs = []
    for reason, _, _ in kinds:
        reply = tms._call("POST", "/v1/sandbox/ndr", {"reason_code": reason, "language": "hi",
                                                      "customer_name": "Test Customer"})
        if not reply.ok:
            raise SystemExit(f"FAIL: the sandbox would not make a test parcel (status {reply.status})")
        awbs.append(reply.body["awb"])
    return awbs


def writes_in_tms(ship):
    return [e["event"] for e in (ship.get("timeline") or []) if e.get("event") != "DELIVERY_FAILED"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="the app's address, e.g. https://ndr.example.com")
    parser.add_argument("--chats", type=int, default=30)
    parser.add_argument("--db", default=config.DB_PATH,
                        help='the app\'s database, to see unsent writes; "" from outside the server (waits 2 minutes)')
    args = parser.parse_args()
    kinds = (KINDS * 2)[:args.chats]

    print(f"Making one fresh sandbox key and {len(kinds)} test parcels under it ...", flush=True)
    key = create_tenant(config.TMS_BASE_URL, f"ndr-live-load-{int(time.time())}")
    tms = TMS(config.TMS_BASE_URL, key)
    awbs = make_parcels(tms, kinds)

    started_at = time.time()
    conv_ids, problems = [None] * len(kinds), []
    ready = threading.Barrier(len(kinds))
    said_yes = [False] * len(kinds)

    def chat(i):
        status, body = post(args.base, "/api/eval/conversations", {"awb": awbs[i], "tms_api_key": key})
        try:
            ready.wait(timeout=600)                     # everyone answers at the same moment
        except threading.BrokenBarrierError:
            pass
        if status != 200:
            problems.append(f"chat {i + 1}: start answered {status}")
            return
        conv_ids[i] = body["conversation_id"]
        for text in (kinds[i][1], "haan"):
            status, _ = post(args.base, f"/api/eval/conversations/{conv_ids[i]}/messages", {"text": text})
            if status != 200:
                problems.append(f"chat {i + 1}: message answered {status}")
                return
        said_yes[i] = True

    print(f"Starting {len(kinds)} chats at once on that one key ...", flush=True)
    threads = [threading.Thread(target=chat, args=(i,)) for i in range(len(kinds))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"All chats answered in {time.time() - started_at:.0f} s. {sum(said_yes)} said yes.", flush=True)

    # The app may still be waiting out the key's limit: its every-minute job sends what is left.
    store = Store(args.db) if args.db else None
    if store is None:
        print("Waiting 2 minutes, then reading every parcel back ...", flush=True)
        time.sleep(120)
    wait_until = time.time() + 600
    while store is not None:
        left = store.rows("SELECT COUNT(*) n FROM outbox WHERE status='pending' AND awb IN (%s)"
                          % ",".join("?" * len(awbs)), tuple(awbs))[0]["n"]
        if left == 0 or time.time() > wait_until:
            break
        print(f"  {left} writes still waiting for the TMS limit; checking again in 15 s", flush=True)
        time.sleep(15)

    print("Reading every parcel back from the TMS ...", flush=True)
    exactly_once, counts = 0, {"re-attempt": [0, 0], "return": [0, 0]}
    for i, awb in enumerate(awbs):
        ship = tms.shipment(awb)
        writes = writes_in_tms(ship.body or {}) if ship.ok else None
        kind = kinds[i][2]
        counts[kind][0] += 1
        if writes is not None and len(writes) == 1:
            exactly_once += 1
            counts[kind][1] += 1
        else:
            problems.append(f"chat {i + 1} ({kind}): {'could not read it' if writes is None else len(writes)} "
                            f"writes in the TMS history")
    outbox = store.rows("SELECT status, COUNT(*) n FROM outbox WHERE awb IN (%s) GROUP BY status"
                        % ",".join("?" * len(awbs)), tuple(awbs)) if store else []

    print()
    print(f"Re-attempts booked exactly once: {counts['re-attempt'][1]}/{counts['re-attempt'][0]}")
    print(f"Returns confirmed exactly once:  {counts['return'][1]}/{counts['return'][0]}")
    if outbox:
        print("Writes in the app's outbox: " + ", ".join(f"{r['n']} {r['status']}" for r in outbox))
    print(f"Total time: {time.time() - started_at:.0f} s")
    for p in problems:
        print("  problem:", p)
    if exactly_once == len(awbs) and not problems:
        print(f"PASS: {len(awbs)} chats at once on one key, every write in the TMS exactly once")
        return 0
    print("FAIL: see the problems above")
    return 1


if __name__ == "__main__":
    sys.exit(main())
