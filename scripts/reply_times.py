"""How fast does the live site answer a customer? Measured from outside.

usage: python scripts/reply_times.py https://ndr.priyanshuraj.xyz [chats]

For each chat it makes a fresh parcel in the TMS sandbox (with a fresh
sandbox key of its own), starts a conversation through the test endpoint,
and times three customer messages: a plain one ("kal shaam ko"), the YES
that writes to the TMS, and a question after the booking. Each time is the
whole round trip from this machine: network both ways, the agent, and for
the YES the write to the TMS and its reply. It prints no key and no
customer data, and writes docs/results/live-reply-times.md.
"""
import json
import os
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config                                    # noqa: E402
from app.tms import TMS, create_tenant                    # noqa: E402

TURNS = [("plain message", "kal shaam ko"), ("YES, with the TMS write", "haan"), ("question after booking", "thank you")]


def post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(r.read())
    return out, (time.monotonic() - started) * 1000


def main():
    base, chats = sys.argv[1].rstrip("/"), int(sys.argv[2]) if len(sys.argv) > 2 else 10
    tms = TMS(config.TMS_BASE_URL, create_tenant(config.TMS_BASE_URL, "ndr-reply-times"))
    times = {name: [] for name, _ in TURNS}
    for i in range(chats):
        made = tms._call("POST", "/v1/sandbox/ndr", {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "hi",
                                                     "customer_name": "Timing Test"})
        start, _ = post(base, "/api/eval/conversations", {"awb": made.body["awb"], "tms_api_key": tms.key})
        for name, text in TURNS:
            _, ms = post(base, f"/api/eval/conversations/{start['conversation_id']}/messages", {"text": text})
            times[name].append(ms)
        print(f"chat {i + 1}/{chats} done", flush=True)
    every = [t for ts in times.values() for t in ts]
    rows = [(name, statistics.median(ts), max(ts), len(ts)) for name, ts in times.items()]
    rows.append(("all messages", statistics.median(every), max(every), len(every)))
    when = datetime.now(timezone.utc).astimezone().strftime("%d %b %Y, %H:%M %Z")
    lines = ["# Reply times on the live site", "",
             f"Measured {when} against {base}, from a machine outside the server (so the network both ways is",
             f"included), over {chats} chats with fresh sandbox parcels. Script: `scripts/reply_times.py`.", "",
             "| Message | Median | Slowest | Messages |", "| --- | --- | --- | --- |"]
    lines += [f"| {n} | {m / 1000:.2f} s | {s / 1000:.2f} s | {k} |" for n, m, s, k in rows]
    lines += ["", "The YES is slower than a plain message because it waits for the TMS to save the booking before",
              "the customer is told it is booked. A message the rules can't read waits for the AI model, which",
              "takes a few seconds."]
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "live-reply-times.md")
    open(out, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
