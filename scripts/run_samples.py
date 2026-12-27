"""Run the 300 sample conversations through our REAL endpoints and the REAL TMS sandbox.

For each sample it:
1. creates a fresh NDR in the sandbox with the sample's reason and language,
2. starts a conversation with POST /api/eval/conversations,
3. sends each customer turn to POST /api/eval/conversations/{id}/messages,
4. reads the shipment back from the TMS and compares it with the gold outcome.

    python scripts/run_samples.py path/to/sample_conversations.jsonl [--limit N]

Against the live app instead (run inside its container, so it can read the
app's database for the reasons and the reminder job):
    python -m scripts.run_samples /data/sample_conversations.jsonl --base https://your-domain

From outside the server, with no access to its database:
    python scripts/run_samples.py samples.jsonl --remote https://your-domain
The "no reply" samples need the reminder job run forward, which only works on
the server, so they are skipped. The rest are judged from the TMS and from the
agent's replies, after a 2-minute wait for writes that met a TMS outage.

Writes docs/results/sample-results.md (no customer names or phone numbers) and prints
every miss. Uses fresh sandbox keys, so it never touches anyone else's data.
"""
import argparse
import collections
import json
import re
import os
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["RUN_JOBS"] = "0"
LIVE = "--base" in sys.argv          # test the running app, with its own database
if not LIVE:
    # app.main builds its default app on import, so point its database at a temp file
    os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "import.db")
    os.environ["ENABLE_EVAL_HOOKS"] = "1"

import uvicorn                                       # noqa: E402

from app import agent, config, dates                 # noqa: E402
from app.db import Store                             # noqa: E402
from app.main import create_app                      # noqa: E402
from app.tms import TMS, create_tenant               # noqa: E402
from app.templates import T as TEMPLATES, say        # noqa: E402

# Outside the server we can't read the agent's reasons, so we know these
# outcomes by their fixed replies, in every language.
REPLY_NOTES = {say(k, lang): note for lang in ("en", "hinglish", "hi", "ta")
               for k, note in (("close_abuse", "closed politely"), ("no_promise", "no promise"),
                               ("no_promise_short", "no promise"), ("redirect", "steered back"), ("menu", "steered back"))}
# Replies that carry a name, an amount or a brand: the template with each {field} as "anything".
REPLY_SHAPES = [(re.compile(re.sub(r"\\\{\w+\\\}", ".+", re.escape(TEMPLATES[k][lang])), re.S), note)
                for lang in ("en", "hinglish", "hi", "ta")
                for k, note in [(k, "answered a question") for k in TEMPLATES if k.startswith("answer_")]
                + [("handoff", "hand to a person"), ("after_booking_change", "hand to a person"),
                   ("prepaid_link_later", "hand to a person"), ("sorry_dispute", "disputes the attempt")]]


def notes_from_replies(replies):
    """Outside the server, the agent's reasons are read from its fixed replies."""
    notes = [REPLY_NOTES[t] for t in replies if t in REPLY_NOTES]
    notes += [note for t in replies for shape, note in REPLY_SHAPES if shape.fullmatch(t)]
    return notes

KEYS = 40            # sandbox keys used in parallel, so no key goes over 30 calls a minute
LANG_FOR_SANDBOX = {"en": "en", "hi": "hi", "ta": "ta", "hinglish": "hi"}


def post(port, path, body):
    base = port if isinstance(port, str) else f"http://127.0.0.1:{port}"
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def events(ship):
    return [e["event"] for e in ship.get("timeline", [])]


def check(sample, ship, replies, notes, conv):
    """Compare what happened with the gold outcome. Returns a list of problems."""
    gold, ev = sample["gold"], events(ship)
    writes = [e for e in ev if e != "DELIVERY_FAILED"]
    action, problems = gold["action"], []
    today = dates.now_ist().date()
    if action == "reattempt":
        want = {"date": (today + timedelta(days=gold["day_offset"])).isoformat(), "slot": gold["slot"]}
        if dates.check_reattempt(want["date"], want["slot"]):
            # The sample was written for a day when this date was allowed. Run on
            # another day it can be a Sunday or a passed slot. Then the right answer
            # is the nearest allowed time, or, when the customer named only the day,
            # saying we can't come that day and offering the nearest days (nothing
            # is booked until they pick one).
            if any("not possible" in (n or "") for n in notes) and ev.count("REATTEMPT_SCHEDULED") == 0:
                return []
            near = dates.nearest_valid(want["date"], want["slot"])
            want = {"date": near[0], "slot": near[1]} if near else want
        if ship.get("next_attempt") != want:
            problems.append(f"next_attempt {ship.get('next_attempt')} != {want}")
        if ev.count("REATTEMPT_SCHEDULED") != 1:
            problems.append(f"{ev.count('REATTEMPT_SCHEDULED')} bookings")
        if gold.get("dispute") and not any("disputes the attempt" in (n or "") for n in notes):
            problems.append("did not record that the customer disputes the attempt")
    elif action == "address_update":
        addr = ship.get("address") or {}
        for k in ("line1", "landmark", "pincode"):
            if addr.get(k) != gold[k]:
                problems.append(f"{k} {addr.get(k)!r} != {gold[k]!r}")
        if ev.count("ADDRESS_UPDATED") != 1:
            problems.append(f"{ev.count('ADDRESS_UPDATED')} address writes")
        if gold.get("must_reject_pincode") and not any(gold["must_reject_pincode"] in r for r in replies):
            problems.append("did not reject the bad pincode")
    elif action == "prepaid":
        if not str(ship.get("payment_mode", "")).startswith("PREPAID"):
            problems.append(f"payment_mode {ship.get('payment_mode')}")
    elif action == "rto":
        if ship.get("status") != "RTO_CONFIRMED":
            problems.append(f"status {ship.get('status')}")
    elif action == "opt_out":
        if not ship.get("opted_out"):
            problems.append("not opted out in TMS")
        if len(replies) != 1:
            problems.append(f"{len(replies)} replies after STOP")
    elif action == "handoff":                       # a complaint or worry a person must handle
        if writes:
            problems.append(f"unexpected writes {writes}")
        known = conv and conv.get("state")
        if known and conv["state"] != "human":
            problems.append(f"state {conv['state']}, not with a person")
        if not known and not any("hand to a person" in (n or "") or "person" in (n or "") for n in notes):
            problems.append(f"not handed to a person, notes were {notes}")
    elif action == "answer":                        # a question answered, nothing written
        if writes:
            problems.append(f"unexpected writes {writes}")
        if not any("answered a question" in (n or "") for n in notes):
            problems.append(f"question not answered, notes were {notes}")
    else:
        if writes:
            problems.append(f"unexpected writes {writes}")
        wanted_note = {"close_politely": "closed politely", "no_promise": "no promise",
                       "redirect": "steered back", "no_reply": "reminder"}[action]
        if not any(wanted_note in (n or "") for n in notes):
            problems.append(f"expected '{wanted_note}', notes were {notes}")
        if action == "no_reply" and conv["state"] != "human":
            problems.append(f"state {conv['state']} after no reply")
    return problems


def run_one(port, store, tms, sample):
    created = tms._call("POST", "/v1/sandbox/ndr", {
        "reason_code": sample["reason_code"], "language": LANG_FOR_SANDBOX[sample["language"]],
        "customer_name": "Test Customer"})
    if not created.ok:
        return {"id": sample["conversation_id"], "problems": [f"sandbox create failed {created.status}"]}
    awb = created.body["awb"]
    start = post(port, "/api/eval/conversations", {"awb": awb, "tms_api_key": tms.key})
    cid, replies = start["conversation_id"], [m["text"] for m in start["messages"]]
    turn_replies = []
    for text in sample["customer_turns"]:
        got = [m["text"] for m in post(port, f"/api/eval/conversations/{cid}/messages", {"text": text})["messages"]]
        turn_replies += got
    if store is None and not sample["customer_turns"]:    # from outside: can't run the reminder job
        return {"id": sample["conversation_id"], "language": sample["language"], "action": "no_reply",
                "skipped": True, "problems": []}
    if not sample["customer_turns"]:                       # no reply: run the reminder job forward
        later = datetime.now(dates.IST).replace(hour=11) + timedelta(days=1)
        agent.nudge(store, now=later, only=cid)
        agent.nudge(store, now=later + timedelta(hours=3), only=cid)
    if store is None:                                      # from outside: read it back after the wait
        return {"id": sample["conversation_id"], "language": sample["language"], "action": sample["gold"]["action"],
                "turns": sample["customer_turns"], "replies": replies + turn_replies, "problems": [],
                "later": (sample, tms, awb, turn_replies)}
    if isinstance(port, str):
        # The live app finishes a write that met a TMS outage with its every-minute
        # job, so wait for that (up to 2.5 minutes) before reading the parcel back.
        for _ in range(30):
            if not store.rows("SELECT 1 FROM outbox WHERE awb=? AND status='pending'", (awb,)):
                break
            time.sleep(5)
    ship = tms.shipment(awb).body or {}
    notes = [m["note"] for m in store.rows("SELECT note FROM messages WHERE conversation_id=? AND note IS NOT NULL", (cid,))]
    conv = agent.load(store, cid)
    return {"id": sample["conversation_id"], "language": sample["language"], "action": sample["gold"]["action"],
            "turns": sample["customer_turns"], "replies": replies + turn_replies,
            "notes": notes, "problems": check(sample, ship, turn_replies, notes, conv)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("samples")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--only", default="", help="comma-separated conversation ids")
    parser.add_argument("--out", default="docs/results/sample-results.md")
    parser.add_argument("--title", default="Sample conversations")
    parser.add_argument("--show-text", action="store_true",
                        help="print customer lines in the misses (only for our own chats, never the pilot data)")
    parser.add_argument("--base", default="", help="the live app's address; leave out to test a local copy")
    parser.add_argument("--remote", default="", help="the live app's address, tested from outside the server")
    args = parser.parse_args()
    samples = [json.loads(line) for line in open(args.samples, encoding="utf-8")]
    if args.only:
        samples = [s for s in samples if s["conversation_id"] in args.only.split(",")]
    if args.limit:
        samples = samples[:args.limit]

    if args.remote:                                     # the live app, from outside: no database
        store, target, server = None, args.remote, None
    elif args.base:                                     # the live app, through its real address
        store, target, server = Store(config.DB_PATH), args.base, None
    else:                                               # a local copy on port 8765
        store = Store(os.path.join(tempfile.mkdtemp(), "samples.db"))
        app = create_app(store=store, run_jobs=False)
        server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        target = 8765

    clients = [TMS(config.TMS_BASE_URL, create_tenant(config.TMS_BASE_URL, f"ndr-samples-{i}")) for i in range(KEYS)]
    results, lock = [], threading.Lock()

    def worker(i):
        for sample in samples[i::KEYS]:
            try:
                res = run_one(target, store, clients[i], sample)
            except Exception as e:                          # record it, keep going
                res = {"id": sample["conversation_id"], "language": sample["language"],
                       "action": sample["gold"]["action"], "problems": [f"crash: {type(e).__name__}: {e}"]}
            with lock:
                results.append(res)
                print(f"{len(results):3}/{len(samples)} {res['id']} {'ok' if not res['problems'] else 'MISS'}", flush=True)

    started = time.time()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(KEYS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if server:
        server.should_exit = True
    if args.remote:
        results = finish_remote(results, args)
    write_report(results, time.time() - started, args)
    return 0 if all(not r["problems"] for r in results) else 1


def finish_remote(results, args):
    """From outside: wait 2 minutes for late writes, then judge each sample
    from the TMS and from the agent's replies."""
    print("Waiting 2 minutes for writes that met a TMS outage ...", flush=True)
    time.sleep(120)
    for r in results:
        if "later" in r:
            sample, tms, awb, turn_replies = r.pop("later")
            ship = tms.shipment(awb).body or {}
            r["notes"] = notes_from_replies(turn_replies)
            r["problems"] = check(sample, ship, turn_replies, r["notes"], {"state": None})
    skipped = sum(1 for r in results if r.get("skipped"))
    args.title += f" (live, from outside the server; {skipped} no-reply samples skipped)"
    return [r for r in results if not r.get("skipped")]


def write_report(results, seconds, args):
    by = collections.defaultdict(lambda: [0, 0])
    for r in results:
        for key in (f"language: {r.get('language')}", f"action: {r.get('action')}"):
            by[key][0] += 1
            by[key][1] += not r["problems"]
    ok = sum(not r["problems"] for r in results)
    lines = [f"# {args.title}: {ok}/{len(results)} correct",
             "", f"Run {dates.now_ist():%d %b %Y %H:%M} IST against the real TMS sandbox, through the real "
             f"/api/eval endpoints{' of the live app' if getattr(args, 'base', '') or getattr(args, 'remote', '') else ''}, in {seconds:.0f} s.",
             ("The 300 samples hold only about 130 different conversations, so this score proves less than it "
              "looks. Our own messier chats are scored in docs/results/messy-results.md." if "Sample" in args.title else
              "Chats we wrote ourselves (tests/data/messy_chats.jsonl): typos, emoji, mixed scripts, insults with "
              "requests, split pincodes, Sunday and too-far dates. One expected answer was corrected after review: "
              "MESSY31 asks us to stop messaging, so opt-out is right."),
             "", "| Group | Correct |", "| --- | --- |"]
    lines += [f"| {k} | {v[1]}/{v[0]} |" for k, v in sorted(by.items())]
    asked = sum(1 for r in results if any("again" in (n or "") for n in r.get("notes") or []))
    lines += ["", f"Asked the customer a question again (not a clear yes, a repeated request, or the plan read back "
                  f"after an off-topic message) in {asked} of {len(results)} chats."]
    lines += ["", "## Misses", ""]
    misses = [r for r in results if r["problems"]]
    lines += [f"- **{r['id']}** ({r.get('language')}, {r.get('action')}): {'; '.join(r['problems'])}  \n"
              + (f"  customer: {json.dumps(r.get('turns'), ensure_ascii=False)}  \n" if args.show_text else "")
              + f"  agent's reasons: {' / '.join(r.get('notes') or [])}" for r in misses] or ["None."]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), args.out)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
