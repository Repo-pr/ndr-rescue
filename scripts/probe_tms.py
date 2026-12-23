"""Probe the Dellivery TMS sandbox and save what we learn to probe_report.json.

WHY: the TMS docs are one page long. Before we write the real client, we
measure how the sandbox really behaves: error codes, the rate limit, paging,
and what happens when the same write is sent twice.

It uses only Python's standard library, so it runs with no installs:
    python scripts/probe_tms.py

It makes its OWN sandbox key, so it never touches anyone else's data.
Phone numbers, names and addresses are masked before anything is saved.
"""
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
# Seconds between calls. Limit is 30/min = one per 2 s, plus room.
# (PROBE_PAUSE lets our own tests run fast against a fake TMS.)
PAUSE = float(os.environ.get("PROBE_PAUSE", "2.2"))
TIMEOUT = 20     # seconds to wait for one reply before we call it "lost"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

calls = []       # one row per HTTP call, for the summary at the end
report = {"base_url": BASE, "started_at": dt.datetime.now(IST).isoformat(), "steps": {}}

# ---------------------------------------------------------------- masking
SECRET_KEYS = {"phone", "name", "customer_name", "line1", "landmark", "address_line"}
PHONE = re.compile(r"\b[6-9]\d{9}\b")


def mask(value):
    """Return a copy with personal data hidden (WHY: legal rule, no PII in logs)."""
    if isinstance(value, dict):
        return {k: ("***" if k in SECRET_KEYS and value[k] else mask(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    if isinstance(value, str):
        return PHONE.sub("**********", value)
    return value


# ---------------------------------------------------------------- one HTTP call
def call(method, path, body=None, key=None, idem=None, pause=True):
    """Send one request. Never raises: errors come back inside the result."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if idem:
        headers["Idempotency-Key"] = idem
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)

    started = time.time()
    status, raw, resp_headers, error = None, b"", {}, None
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            status, raw, resp_headers = resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:          # 4xx / 5xx still have a body
        status, raw, resp_headers = e.code, e.read(), dict(e.headers)
    except Exception as e:                       # timeout, connection reset...
        error = f"{type(e).__name__}: {e}"
    ms = round((time.time() - started) * 1000)

    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = raw.decode(errors="replace")[:3000]

    # Keep only the headers that tell us about limits, retries or dedupe.
    keep = {k: v for k, v in resp_headers.items()
            if any(w in k.lower() for w in ("retry", "ratelimit", "rate-limit", "idempot", "request-id", "content-type"))}
    calls.append({"method": method, "path": path.split("?")[0], "status": status, "ms": ms, "error": error})
    print(f"  {method:4} {path[:60]:60} -> {status or error} ({ms} ms)")
    if pause:
        time.sleep(PAUSE)
    return {"status": status, "ms": ms, "error": error, "headers": keep, "body": mask(parsed)}


def items_of(body):
    """The NDR list may be the body itself or sit under a key like 'data'."""
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in ("data", "items", "ndrs", "results", "events"):
            if isinstance(body.get(k), list):
                return body[k]
    return []


def ist_day(offset):
    """Today + offset days in IST, as YYYY-MM-DD."""
    return (dt.datetime.now(IST).date() + dt.timedelta(days=offset)).isoformat()


def next_valid_day():
    """First day from tomorrow that is not a Sunday."""
    for offset in range(1, 4):
        day = dt.datetime.now(IST).date() + dt.timedelta(days=offset)
        if day.weekday() != 6:      # Monday=0 ... Sunday=6
            return day.isoformat()
    return ist_day(1)


def next_sunday():
    today = dt.datetime.now(IST).date()
    return (today + dt.timedelta(days=(6 - today.weekday()) or 7)).isoformat()


def write(key, path, body, idem, awb):
    """A write, retried with the SAME key on 5xx or a lost reply.

    WHY: this is exactly the case the TMS warns about. If a reply is lost we
    also read the shipment, to see whether the write happened anyway.
    """
    attempts = []
    for _ in range(4):
        r = call("POST", path, body, key=key, idem=idem)
        attempts.append(r)
        if r["status"] is not None and r["status"] < 500:
            break
        after = call("GET", f"/v1/shipments/{awb}", key=key)
        attempts.append({"check_after_failure": after})
    return attempts


# ---------------------------------------------------------------- the probe
def main():
    steps = report["steps"]
    print(f"Probing {BASE}  (about 8 minutes, it waits between calls on purpose)")

    print("\n1. Docs page")
    steps["docs"] = call("GET", "/")

    print("\n2. Make our own sandbox key")
    tenant = call("POST", "/v1/sandbox/tenants", {"name": f"ndr-probe-{uuid.uuid4().hex[:6]}"})
    key, key_field = None, None
    body = tenant["body"] if isinstance(tenant["body"], dict) else {}
    for k in ("key", "api_key", "apiKey", "token", "tms_api_key"):
        if isinstance(body.get(k), str):
            key, key_field = body[k], k
            break
    # Save the reply, but never the full key (WHY: no secrets in files we share).
    if key_field:
        body = {**body, key_field: key[:4] + "***"}
    steps["tenant"] = {**tenant, "body": body or tenant["body"]}
    if not key:
        print("Could not find a key in the reply. Saving what we have.")
        return

    print("\n3. Calls without a key, and with a wrong key")
    steps["no_key"] = call("GET", "/v1/ndr?status=open&page=1&per_page=50")
    steps["bad_key"] = call("GET", "/v1/ndr?status=open&page=1&per_page=50", key="wrong-key")

    print("\n4. Walk every page of the open NDR feed")
    first = call("GET", "/v1/ndr?status=open&page=1&per_page=50", key=key)
    steps["feed_page1"] = {**first, "body": "(shape below)"}
    steps["feed_shape"] = {
        "top_level_keys": list(first["body"].keys()) if isinstance(first["body"], dict) else "list",
        "first_item": items_of(first["body"])[:1],
        "non_list_fields": {k: v for k, v in first["body"].items() if not isinstance(v, list)}
        if isinstance(first["body"], dict) else None,
    }
    all_items, page, seen_pages = list(items_of(first["body"])), 2, 1
    nxt = first["body"].get("next_page") if isinstance(first["body"], dict) else None
    while nxt and seen_pages < 60:
        r = call("GET", f"/v1/ndr?status=open&page={nxt}&per_page=50", key=key)
        if r["status"] != 200:          # a flaky page: try it once more
            r = call("GET", f"/v1/ndr?status=open&page={nxt}&per_page=50", key=key)
        all_items += items_of(r["body"])
        nxt = r["body"].get("next_page") if isinstance(r["body"], dict) else None
        seen_pages += 1
    ids = [i.get("ndr_id") for i in all_items]
    reasons = {}
    for i in all_items:
        reasons[i.get("reason_code")] = reasons.get(i.get("reason_code"), 0) + 1
    steps["feed_walk"] = {
        "pages": seen_pages, "items": len(all_items), "unique_ndr_ids": len(set(ids)),
        "reason_codes": reasons, "first_ids": ids[:3], "first_awbs": [i.get("awb") for i in all_items[:3]],
    }
    steps["feed_per_page_100"] = call("GET", "/v1/ndr?status=open&page=1&per_page=100", key=key)
    steps["feed_per_page_100"]["count"] = len(items_of(steps["feed_per_page_100"]["body"]))
    steps["feed_per_page_100"]["body"] = "(trimmed)"
    steps["feed_closed"] = call("GET", "/v1/ndr?status=closed&page=1&per_page=50", key=key)
    steps["feed_closed"]["count"] = len(items_of(steps["feed_closed"]["body"]))
    steps["feed_closed"]["body"] = steps["feed_closed"]["body"] if steps["feed_closed"]["count"] < 2 else "(trimmed)"

    awbs = [i.get("awb") for i in all_items if i.get("awb")]
    if len(awbs) < 10:
        print("Fewer than 10 AWBs in the feed, so the write tests are skipped.")
        return
    a, a2, b, c, d, e, f, g = awbs[:8]
    pin_b = next((i["address"]["pincode"] for i in all_items if i.get("awb") == b and i.get("address")), "110016")

    print("\n5. One NDR by AWB, one shipment")
    steps["ndr_by_awb"] = call("GET", f"/v1/ndr?awb={a}", key=key)
    steps["shipment_before"] = call("GET", f"/v1/shipments/{a}", key=key)
    steps["shipment_unknown"] = call("GET", "/v1/shipments/NOPE123", key=key)

    print("\n6. Pincodes")
    steps["pincodes"] = {p: call("GET", f"/v1/pincodes/{p}", key=key)
                         for p in (pin_b, "110016", "41102", "999999", "abcdef")}

    day = next_valid_day()
    print(f"\n7. Re-attempt idempotency on one shipment (date {day})")
    k1 = f"probe-{uuid.uuid4().hex}"
    body1 = {"date": day, "slot": "morning", "note": "probe"}
    steps["reattempt_first"] = write(key, f"/v1/shipments/{a}/reattempt", body1, k1, a)
    steps["reattempt_same_key_same_body"] = call("POST", f"/v1/shipments/{a}/reattempt", body1, key=key, idem=k1)
    steps["reattempt_new_key_same_body"] = call("POST", f"/v1/shipments/{a}/reattempt", body1, key=key,
                                                idem=f"probe-{uuid.uuid4().hex}")
    steps["reattempt_new_key_new_slot"] = call("POST", f"/v1/shipments/{a}/reattempt",
                                               {**body1, "slot": "evening"}, key=key,
                                               idem=f"probe-{uuid.uuid4().hex}")
    steps["reattempt_same_key_new_body"] = call("POST", f"/v1/shipments/{a}/reattempt",
                                                {**body1, "slot": "afternoon"}, key=key, idem=k1)
    steps["shipment_after_reattempts"] = call("GET", f"/v1/shipments/{a}", key=key)
    steps["no_key_twice"] = [call("POST", f"/v1/shipments/{a2}/reattempt", body1, key=key) for _ in range(2)]
    steps["shipment_after_no_key_twice"] = call("GET", f"/v1/shipments/{a2}", key=key)

    print("\n8. Re-attempt date rules")
    bad = {"sunday": {"date": next_sunday(), "slot": "morning"},
           "four_days_ahead": {"date": ist_day(4), "slot": "morning"},
           "yesterday": {"date": ist_day(-1), "slot": "morning"},
           "bad_slot": {"date": day, "slot": "night"},
           "bad_format": {"date": "24-12-2026", "slot": "morning"},
           "missing_slot": {"date": day}}
    steps["reattempt_rules"] = {name: call("POST", f"/v1/shipments/{f}/reattempt", b_, key=key,
                                           idem=f"probe-{uuid.uuid4().hex}") for name, b_ in bad.items()}
    steps["reattempt_today_morning"] = call("POST", f"/v1/shipments/{g}/reattempt",
                                            {"date": ist_day(0), "slot": "morning"}, key=key,
                                            idem=f"probe-{uuid.uuid4().hex}")

    print("\n9. Address update")
    addr = {"line1": "Flat 1, Probe Street", "landmark": "Probe Park", "city": "Delhi"}
    steps["address_unserved_pincode"] = call("POST", f"/v1/shipments/{b}/address", {**addr, "pincode": "999999"},
                                             key=key, idem=f"probe-{uuid.uuid4().hex}")
    steps["address_5_digit_pincode"] = call("POST", f"/v1/shipments/{b}/address", {**addr, "pincode": "41102"},
                                            key=key, idem=f"probe-{uuid.uuid4().hex}")
    k2 = f"probe-{uuid.uuid4().hex}"
    steps["address_valid"] = write(key, f"/v1/shipments/{b}/address", {**addr, "pincode": pin_b}, k2, b)
    steps["address_valid_replay"] = call("POST", f"/v1/shipments/{b}/address", {**addr, "pincode": pin_b},
                                         key=key, idem=k2)
    steps["shipment_after_address"] = call("GET", f"/v1/shipments/{b}", key=key)

    print("\n10. Prepaid switch, return (RTO), opt-out")
    k3 = f"probe-{uuid.uuid4().hex}"
    steps["prepaid"] = write(key, f"/v1/shipments/{c}/payment-mode", {"mode": "prepaid"}, k3, c)
    steps["prepaid_replay"] = call("POST", f"/v1/shipments/{c}/payment-mode", {"mode": "prepaid"}, key=key, idem=k3)
    steps["payment_mode_invalid"] = call("POST", f"/v1/shipments/{c}/payment-mode", {"mode": "cash"},
                                         key=key, idem=f"probe-{uuid.uuid4().hex}")
    steps["shipment_after_prepaid"] = call("GET", f"/v1/shipments/{c}", key=key)
    steps["rto"] = write(key, f"/v1/shipments/{d}/rto", {"reason": "probe: customer says not ordered"},
                         f"probe-{uuid.uuid4().hex}", d)
    steps["reattempt_after_rto"] = call("POST", f"/v1/shipments/{d}/reattempt", body1, key=key,
                                        idem=f"probe-{uuid.uuid4().hex}")
    steps["shipment_after_rto"] = call("GET", f"/v1/shipments/{d}", key=key)
    steps["opt_out"] = write(key, f"/v1/shipments/{e}/opt-out", {}, f"probe-{uuid.uuid4().hex}", e)
    steps["reattempt_after_opt_out"] = call("POST", f"/v1/shipments/{e}/reattempt", body1, key=key,
                                            idem=f"probe-{uuid.uuid4().hex}")
    steps["shipment_after_opt_out"] = call("GET", f"/v1/shipments/{e}", key=key)
    steps["feed_after_writes"] = call("GET", f"/v1/ndr?awb={a}", key=key)

    print("\n11. Make a fresh NDR")
    new = call("POST", "/v1/sandbox/ndr", {"reason_code": "ADDRESS_ISSUE", "language": "ta",
                                           "customer_name": "Probe Test"}, key=key)
    steps["sandbox_new_ndr"] = new
    new_awb = new["body"].get("awb") if isinstance(new["body"], dict) else None
    if new_awb:
        steps["sandbox_new_ndr_lookup"] = call("GET", f"/v1/ndr?awb={new_awb}", key=key)
    steps["feed_page1_after_new"] = call("GET", "/v1/ndr?status=open&page=1&per_page=50", key=key)
    steps["feed_page1_after_new"]["first_awbs"] = [i.get("awb") for i in items_of(steps["feed_page1_after_new"]["body"])[:3]]
    steps["feed_page1_after_new"]["body"] = "(trimmed)"

    print("\n12. Flakiness: 30 reads of one shipment")
    steps["flaky_reads"] = [call("GET", f"/v1/shipments/{a}", key=key)["status"] for _ in range(30)]

    print("\n13. Rate limit: wait 61 s so the minute is fresh, then 40 reads with no pause")
    time.sleep(61)   # WHY: earlier calls used up part of this minute's 30
    burst = [call("GET", f"/v1/shipments/{a}", key=key, pause=False) for _ in range(40)]
    first_429 = next((n for n, r in enumerate(burst) if r["status"] == 429), None)
    steps["burst"] = {"statuses": [r["status"] for r in burst], "first_429_at_call": first_429,
                      "headers_on_429": burst[first_429]["headers"] if first_429 is not None else None,
                      "body_on_429": burst[first_429]["body"] if first_429 is not None else None}
    if first_429 is not None:
        wait = burst[first_429]["headers"].get("Retry-After") or burst[first_429]["headers"].get("retry-after") or "60"
        print(f"  waiting {wait}s, as Retry-After says")
        time.sleep(float(wait) + 1)
        steps["after_retry_after"] = call("GET", f"/v1/shipments/{a}", key=key)


def summary():
    by_status = {}
    for c in calls:
        s = str(c["status"] or "no reply")
        by_status[s] = by_status.get(s, 0) + 1
    five = sum(1 for c in calls if c["status"] and c["status"] >= 500)
    lost = [c for c in calls if c["status"] is None]
    report["summary"] = {
        "calls": len(calls), "by_status": by_status,
        "server_errors_5xx": five, "share_5xx": round(five / max(len(calls), 1), 3),
        "no_reply": len(lost), "no_reply_on_writes": sum(1 for c in lost if c["method"] == "POST"),
        "median_ms": statistics.median([c["ms"] for c in calls]) if calls else None,
        "slowest_ms": max((c["ms"] for c in calls), default=None),
    }
    report["calls"] = calls
    report["finished_at"] = dt.datetime.now(IST).isoformat()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped early. Saving what we have.")
    except Exception as e:      # save the report even if something unexpected breaks
        report["crash"] = f"{type(e).__name__}: {e}"
        print("Unexpected error:", report["crash"])
    summary()
    with open("probe_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    print("\nSaved probe_report.json")
    print(json.dumps(report["summary"], indent=2))
    sys.exit(0)
