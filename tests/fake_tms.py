import threading
"""A fake TMS that behaves like the real sandbox did in the probe.

It plugs into tms.TMS as its `transport`, so tests never touch the network.
Knobs let a test make it nastier: random 500s, and writes that succeed but
whose reply is lost (the case the brief warns about).
"""
import random
import re
from datetime import date, timedelta


_KEY_LOCK = threading.RLock()


class FakeClock:
    """Pretend time. sleep() moves it forward instantly, so tests run fast."""

    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += max(0.0, seconds)


class FakeTMS:
    def __init__(self, clock, awbs=10, page_size=50, fail_rate=0.0, lose_rate=0.0,
                 today=date(2026, 12, 23), seed=1, key="tms_test"):
        self.clock = clock
        self.key = key
        self.page_size = page_size
        self.fail_rate = fail_rate      # share of calls answered with a 500
        self.lose_rate = lose_rate      # share of writes applied but reply lost
        self.today = today
        self.rng = random.Random(seed)
        self.down = False               # True: every call gets no reply, at once
        self.hang = False               # True: every call hangs until its timeout, then no reply
        self.timeouts = []              # the timeout the client gave each call
        self.calls = []                 # (time, method, path) of every call
        self.seen_keys = {}             # Idempotency-Key -> saved reply
        self.ships = {f"AWB{i:04}": {"awb": f"AWB{i:04}", "status": "NDR", "next_attempt": None,
                                     "opted_out": False, "payment_mode": "COD",
                                     "address": {"line1": "1 Old Road", "city": "Delhi", "pincode": "110016"},
                                     "timeline": [{"event": "DELIVERY_FAILED"}], "ndr": "open"}
                      for i in range(awbs)}
        self.served = {"110016", "400012", "400021", "560038"}
        # What GET /v1/ndr?awb= returns for each parcel (tests change these).
        self.ndrs = {a: {"ndr_id": "N" + a, "awb": a, "brand": "Plum", "reason_code": "CUSTOMER_NOT_REACHABLE",
                         "attempt_no": 1, "payment_mode": "COD", "cod_amount": 499,
                         "customer": {"name": "Ravi Kumar", "phone": "0000000000", "preferred_language": None},
                         "address": {"line1": "1 Old Road", "city": "Delhi", "pincode": "110016"},
                         "status": "open"} for a in self.ships}

    # ------------------------------------------------------------ helpers
    def add_ndr(self, awb):
        """A brand-new NDR, added at the END of the list like the real TMS."""
        self.ships[awb] = {"awb": awb, "status": "NDR", "next_attempt": None, "opted_out": False,
                           "payment_mode": "COD", "address": {"line1": "2 New Road", "city": "Delhi",
                                                              "pincode": "110016"},
                           "timeline": [{"event": "DELIVERY_FAILED"}], "ndr": "open"}
        self.ndrs[awb] = {"ndr_id": "N" + awb, "awb": awb, "brand": "Plum", "reason_code": "CUSTOMER_NOT_REACHABLE",
                          "attempt_no": 1, "payment_mode": "COD", "cod_amount": 499,
                          "customer": {"name": "Ravi Kumar", "phone": "0000000000", "preferred_language": None},
                          "address": {"line1": "2 New Road", "city": "Delhi", "pincode": "110016"},
                          "status": "open"}

    def bookings(self, awb):
        """How many times this shipment was booked for a re-attempt."""
        return sum(1 for e in self.ships[awb]["timeline"] if e["event"] == "REATTEMPT_SCHEDULED")

    def writes_sent(self):
        return sum(1 for _, m, _ in self.calls if m == "POST")

    def _limited(self):
        recent = [t for t, _, _ in self.calls if self.clock.now() - t < 60]
        return len(recent) > 30

    # ------------------------------------------------------------ the transport
    def __call__(self, method, url, headers, body, timeout):
        path = url.split("cloudfront.net", 1)[-1] if "cloudfront.net" in url else re.sub(r"^https?://[^/]+", "", url)
        self.calls.append((self.clock.now(), method, path))
        self.timeouts.append(timeout)
        if self.hang:
            self.clock.sleep(timeout)
            return None, {}, None
        if self.down:
            return None, {}, None
        if headers.get("Authorization") != f"Bearer {self.key}":
            return 401, {}, {"error": {"code": "UNAUTHORIZED"}}
        if self._limited():
            return 429, {"retry-after": "8"}, {"error": {"code": "RATE_LIMITED"}}
        if self.rng.random() < self.fail_rate:
            return 500, {}, {"error": {"code": "INTERNAL"}}
        if method == "GET":
            return self._get(path)
        return self._post(path, body, headers.get("Idempotency-Key"))

    def _get(self, path):
        m = re.match(r"/v1/ndr\?awb=([^&]+)$", path)
        if m:
            item = self.ndrs.get(m.group(1))
            return 200, {}, {"data": [item] if item else [], "page": 1, "next_page": None}
        m = re.match(r"/v1/ndr\?status=(\w+)&page=(\d+)", path)
        if m:
            items = [dict(self.ndrs[a], status=s["ndr"]) for a, s in self.ships.items() if s["ndr"] == m.group(1)]
            page = int(m.group(2))
            chunk = items[(page - 1) * self.page_size: page * self.page_size]
            more = page * self.page_size < len(items)
            return 200, {}, {"data": chunk, "page": page, "total": len(items),
                             "next_page": page + 1 if more else None}
        m = re.match(r"/v1/shipments/(\w+)$", path)
        if m:
            ship = self.ships.get(m.group(1))
            return (200, {}, dict(ship)) if ship else (404, {}, {"error": {"code": "NOT_FOUND"}})
        m = re.match(r"/v1/pincodes/(\w+)$", path)
        if m:
            pin = m.group(1)
            if not pin.isdigit():
                return 404, {}, {"error": {"code": "NOT_FOUND"}}
            valid = len(pin) == 6
            return 200, {}, {"pincode": pin, "valid": valid, "serviceable": valid and pin in self.served}
        return 404, {}, {"error": {"code": "NOT_FOUND"}}

    def _post(self, path, body, key):
        # A real server handles one key atomically: two requests with the same key at the same moment book once.
        with _KEY_LOCK:
            return self._post_locked(path, body, key)

    def _post_locked(self, path, body, key):
        if key and key in self.seen_keys:                  # replay: no new booking
            status, saved = self.seen_keys[key]
            return status, {"idempotent-replay": "true"}, saved
        if path == "/v1/sandbox/ndr":                    # a fresh test parcel
            awb = f"SBX{len(self.ships):05}"
            self.add_ndr(awb)
            return 201, {}, {"awb": awb, "ndr_id": "N" + awb}
        m = re.match(r"/v1/shipments/(\w+)/([\w-]+)$", path)
        ship = self.ships.get(m.group(1)) if m else None
        if not ship:
            return 404, {}, {"error": {"code": "NOT_FOUND"}}
        status, reply = self._apply(ship, m.group(2), body or {})
        if key and status == 200:          # probe: a 422 is NOT saved under its key
            self.seen_keys[key] = (status, reply)
        if status == 200 and self.rng.random() < self.lose_rate:
            return None, {}, None                          # applied, but the reply is lost
        return status, {}, reply

    def _apply(self, ship, action, body):
        if ship["opted_out"] and action != "opt-out":
            return 409, {"error": {"code": "OPTED_OUT"}}
        if action == "reattempt":
            if body.get("slot") not in ("morning", "afternoon", "evening"):
                return 422, {"error": {"code": "BAD_SLOT"}}
            try:
                day = date.fromisoformat(body.get("date", ""))
            except ValueError:
                return 422, {"error": {"code": "BAD_DATE"}}
            if not self.today <= day <= self.today + timedelta(days=3) or day.weekday() == 6:
                return 422, {"error": {"code": "BAD_DATE"}}
            ship.update(status="REATTEMPT_SCHEDULED", ndr="closed",
                        next_attempt={"date": body["date"], "slot": body["slot"]})
            ship["last_note"] = body.get("note")                 # what the rider will read
            ship["timeline"].append({"event": "REATTEMPT_SCHEDULED"})
        elif action == "address":
            pin = str(body.get("pincode", ""))
            if len(pin) != 6:
                return 422, {"error": {"code": "BAD_PINCODE"}}
            if pin not in self.served:
                return 422, {"error": {"code": "NOT_SERVICEABLE"}}
            ship["address"] = {k: body.get(k) for k in ("line1", "landmark", "city", "pincode")}
            ship["timeline"].append({"event": "ADDRESS_UPDATED"})
        elif action == "payment-mode":
            ship["payment_mode"] = "PREPAID_PENDING"
            ship["timeline"].append({"event": "PAYMENT_MODE_CHANGED"})
            if getattr(self, "give_payment_link", True):          # the real sandbox sends one
                ship["payment_link"] = f"https://pay.example.test/{ship['awb']}"
        elif action == "rto":
            ship.update(status="RTO_CONFIRMED", ndr="closed")
            ship["timeline"].append({"event": "RTO_CONFIRMED"})
        elif action == "opt-out":
            ship["opted_out"] = True
            ship["timeline"].append({"event": "CUSTOMER_OPTED_OUT"})
        return 200, {k: v for k, v in ship.items() if k != "timeline"}
