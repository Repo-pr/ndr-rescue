"""Check intake against the REAL sandbox: walk all open NDRs at half the rate
limit, add a new NDR mid-way, and confirm one conversation per NDR.

    python scripts/smoke_intake.py
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config, intake, timeline           # noqa: E402
from app.db import Store                           # noqa: E402
from app.tms import TMS, create_tenant             # noqa: E402


def main():
    key = create_tenant(config.TMS_BASE_URL, "ndr-intake-smoke")
    tms = TMS(config.TMS_BASE_URL, key)
    store = Store(os.path.join(tempfile.mkdtemp(), "intake.db"))
    t0 = time.time()
    new = intake.poll(store, tms)
    print(f"first walk: {new} new NDRs in {time.time() - t0:.0f} s")
    made = tms._call("POST", "/v1/sandbox/ndr", {"reason_code": "ADDRESS_ISSUE", "language": "ta",
                                                 "customer_name": "Smoke Test"})
    awb = made.body["awb"]
    print("webhook for a fresh NDR:", intake.from_webhook(store, tms, {"event": "ndr.created", "data": {"awb": awb}}))
    print("same webhook again:", intake.from_webhook(store, tms, {"awb": awb}))
    t0 = time.time()
    print(f"second walk: {intake.poll(store, tms)} new (expected 0) in {time.time() - t0:.0f} s")
    print("contacted:", intake.contact_next(store, tms, limit=5), "then", intake.contact_next(store, tms, limit=5))
    n = store.rows("SELECT COUNT(*) n, COUNT(DISTINCT ndr_id) d FROM ndrs")[0]
    c = store.rows("SELECT COUNT(*) n, COUNT(DISTINCT awb) d FROM conversations")[0]
    print(f"ndrs rows {n['n']} distinct {n['d']}; conversations {c['n']} distinct parcels {c['d']}")
    top = store.rows("SELECT awb, cod_amount FROM ndrs WHERE conversation_id IS NOT NULL ORDER BY cod_amount DESC")
    print("contacted COD amounts:", [r["cod_amount"] for r in top])
    print("timeline kinds for the fresh NDR:", [i["kind"] for i in timeline.show(store, tms.tenant, awb)])


if __name__ == "__main__":
    main()
