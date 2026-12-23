"""Client for the Dellivery TMS: rate limit, retries, time limits and pages.

What the probe measured (docs/tms-probe.md):
- 30 calls a minute per key, then 429 with a `retry-after` header.
- About 5% random 500s, sometimes two in a row.
- Pages of at most 50 NDRs, with `next_page` null at the end.
- It ignores a repeated write ONLY if it carries the same Idempotency-Key.
"""
import hashlib
import http.client
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import quote

RETRYABLE = {500, 502, 503, 504}
TRY_TIMEOUT = 5.0           # seconds to wait for one reply before calling it lost

# Which URL each write goes to.
WRITE_PATHS = {
    "reattempt": "reattempt",
    "address": "address",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}

# Hindi (Devanagari) and Tamil digits, mapped to 0-9. Customers type both.
NATIVE_DIGITS = {**{0x0966 + i: str(i) for i in range(10)},
                 **{0x0BE6 + i: str(i) for i in range(10)}}


class TMSUnavailable(Exception):
    """The TMS kept failing after every retry."""


@dataclass
class Reply:
    status: int | None          # None means no reply at all (timeout, lost or cut-off reply)
    body: dict | None
    headers: dict = field(default_factory=dict)
    tries: list = field(default_factory=list)   # status of every try, None = no reply

    @property
    def ok(self):
        return self.status is not None and 200 <= self.status < 300

    @property
    def error_code(self):
        """The TMS error code, like BAD_DATE, from {"error": {"code": ...}}."""
        if isinstance(self.body, dict) and isinstance(self.body.get("error"), dict):
            return self.body["error"].get("code")
        return None


def tenant_of(key):
    """A short fingerprint of a key, safe to store (the key itself is not)."""
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def clean_pincode(text):
    """'४०००२१' or ' 400 021 ' -> '400021'. None unless it is exactly 6 digits 0-9.

    WHY: Python's isdigit() says yes to Hindi digits, but the URL needs 0-9.
    """
    pin = str(text or "").translate(NATIVE_DIGITS).replace(" ", "")
    return pin if re.fullmatch(r"[0-9]{6}", pin) else None


def part(text):
    """Make text safe inside a URL path: 'AWB ४/1' -> 'AWB%20%E0%A5%AA%2F1'."""
    return quote(str(text), safe="")


def urllib_transport(method, url, headers, body, timeout):
    """Send one real HTTP request. Returns (status, headers, body).

    status is None when no full reply came back. We keep this tiny function
    apart so tests can swap in a fake TMS without touching the network.
    """
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, raw, hdrs = resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:     # 4xx and 5xx still carry a body
        try:
            status, raw, hdrs = e.code, e.read(), e.headers
        except (OSError, http.client.HTTPException):
            return None, {}, None
    except (OSError, http.client.HTTPException):
        # OSError: timeout, reset, DNS. HTTPException: a reply cut off
        # midway (IncompleteRead) or garbled. Either way we have no reply.
        return None, {}, None
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    # Header names in lower case: the TMS sends "retry-after" in lower case.
    return status, {k.lower(): v for k, v in dict(hdrs).items()}, parsed


class RateLimiter:
    """At most `limit` calls in any `per` seconds, counted over a sliding window."""

    def __init__(self, limit=29, per=60.0, clock=time.monotonic, sleep=time.sleep):
        # 29, not 30: one spare call, so a clock difference never costs us a 429.
        self.limit, self.per, self.clock, self.sleep = limit, per, clock, sleep
        self.calls = deque()                # times of recent calls, oldest first
        self.lock = threading.Lock()

    def wait(self, deadline=None):
        """Wait for a free call. Returns False, without waiting, if that would
        take us past the deadline."""
        while True:
            with self.lock:
                now = self.clock()
                while self.calls and now - self.calls[0] >= self.per:
                    self.calls.popleft()    # forget calls older than the window
                if len(self.calls) < self.limit:
                    self.calls.append(now)
                    return True
                # At least 10 ms: rounding can make the gap a tiny fraction,
                # and sleeping almost zero would spin forever.
                pause = max(0.01, self.per - (now - self.calls[0]))
            if deadline is not None and self.clock() + pause >= deadline:
                return False
            self.sleep(pause)               # sleep outside the lock


# One limiter per key, shared by every client using that key. WHY: the limit
# is per key, so two parts of our app must not each think they have 30.
_limiters = {}
_limiters_lock = threading.Lock()


def limiter_for(key):
    with _limiters_lock:
        return _limiters.setdefault(tenant_of(key), RateLimiter())


def backoff(failures):
    """Wait a little longer after each failure: 0.5 s, 1 s, 2 s, 4 s, 8 s, plus jitter."""
    return min(8.0, 0.5 * 2 ** failures) + random.uniform(0, 0.3)


def retry_after(headers):
    try:
        return min(60.0, float(headers.get("retry-after", 5)))
    except ValueError:
        return 5.0


class TMS:
    def __init__(self, base_url, key, transport=urllib_transport, sleep=time.sleep,
                 limiter=None, max_tries=6, timeout=TRY_TIMEOUT, max_429_waits=20,
                 clock=time.monotonic):
        self.base_url = base_url.rstrip("/")
        self.key = key
        self.tenant = tenant_of(key)
        self.transport = transport
        self.sleep = sleep
        self.limiter = limiter or limiter_for(key)
        self.max_tries = max_tries
        self.max_429_waits = max_429_waits
        self.timeout = timeout
        self.clock = clock

    def _call(self, method, path, body=None, idem_key=None, deadline=None):
        """One request, retried on 429, 5xx and no reply. Returns the last Reply.

        A write is retried with the SAME Idempotency-Key, so a retry after a
        lost reply is safe: the TMS replays its first answer.

        deadline is a time on self.clock. We never start a try, wait for the
        rate limiter or sleep past it, and never sleep after the last try.
        """
        headers = {"Authorization": f"Bearer {self.key}",
                   "Content-Type": "application/json", "Accept": "application/json"}
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        reply = Reply(None, None)
        tries = reply.tries
        failures, waits = 0, 0
        while True:
            if deadline is not None and self.clock() >= deadline:
                return reply
            if not self.limiter.wait(deadline) and deadline is None:
                return reply
            # A call with a deadline is a customer waiting for an answer. If our
            # own count says "wait past the deadline", we try anyway: the TMS's
            # own 429 + retry-after is the real limit (testers may share the key,
            # so our count can be wrong either way). Polling has no deadline, so
            # it always waits for our count.
            timeout = self.timeout
            if deadline is not None:
                timeout = max(0.1, min(timeout, deadline - self.clock()))
            status, hdrs, parsed = self.transport(method, self.base_url + path, headers,
                                                  body, timeout)
            tries.append(status)
            reply = Reply(status, parsed, hdrs, tries)
            if status == 429:
                # ALWAYS obey retry-after, even if our own count says we have
                # calls left: their tests may share this key, so our count can
                # be wrong. A 429 is not a failure, so it has its own budget.
                waits += 1
                if waits >= self.max_429_waits:
                    return reply
                pause = retry_after(hdrs)
            elif status is None or status in RETRYABLE:
                failures += 1
                if failures >= self.max_tries:
                    return reply                    # last try: no sleep after it
                pause = backoff(failures - 1)
            else:
                return reply                        # success, or a 4xx not worth retrying
            if deadline is not None and self.clock() + pause >= deadline:
                return reply                        # sleeping would pass the deadline
            self.sleep(pause)

    # ------------------------------------------------------------ reads
    def ndr_page(self, status="open", page=1):
        return self._call("GET", f"/v1/ndr?status={part(status)}&page={int(page)}&per_page=50")

    def iter_ndrs(self, status="open"):
        """Yield every NDR, page by page, until next_page is null."""
        page = 1
        while page:
            reply = self.ndr_page(status, page)
            if not reply.ok:
                raise TMSUnavailable(f"NDR page {page}: status {reply.status}")
            yield from reply.body.get("data", [])
            page = reply.body.get("next_page")

    def ndr(self, awb, deadline=None):
        """The NDR for one parcel, None if there is none. Raises if the TMS is down.

        WHY raise: "no such parcel" and "TMS down" need different answers to
        the customer, so they must not look the same.
        """
        reply = self._call("GET", f"/v1/ndr?awb={part(awb)}", deadline=deadline)
        if reply.status == 404:
            return None
        if not reply.ok:
            raise TMSUnavailable(f"NDR lookup: status {reply.status}")
        items = (reply.body or {}).get("data", [])
        return items[0] if items else None

    def shipment(self, awb, deadline=None):
        return self._call("GET", f"/v1/shipments/{part(awb)}", deadline=deadline)

    def pincode(self, pin, deadline=None):
        """Returns {"valid": bool, "serviceable": bool}, or None if the TMS is down."""
        clean = clean_pincode(pin)
        if clean is None:                       # not 6 digits: no need to ask the TMS
            return {"valid": False, "serviceable": False}
        reply = self._call("GET", f"/v1/pincodes/{clean}", deadline=deadline)
        if reply.ok:
            return reply.body
        if reply.status == 404:
            return {"valid": False, "serviceable": False}
        return None

    # ------------------------------------------------------------ writes
    def write(self, awb, action, payload, idem_key, deadline=None):
        """Send one write. Use outbox.write() instead: it saves the key first.

        A write without a key is refused here. WHY: retrying a write with no
        key is exactly how a courier gets the same shipment twice.
        """
        if not idem_key:
            raise ValueError("every TMS write needs an Idempotency-Key")
        return self._call("POST", f"/v1/shipments/{part(awb)}/{WRITE_PATHS[action]}",
                          payload, idem_key=idem_key, deadline=deadline)


def create_tenant(base_url, name, transport=urllib_transport):
    """Make a fresh sandbox key (used by scripts and tests, not by the app)."""
    status, _, body = transport("POST", base_url.rstrip("/") + "/v1/sandbox/tenants",
                                {"Content-Type": "application/json"}, {"name": name}, 15)
    if status != 201 or not body or "api_key" not in body:
        raise TMSUnavailable(f"could not create a tenant: status {status}")
    return body["api_key"]
