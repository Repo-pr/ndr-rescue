"""Plan item 5: the fewest tries left first, then the most rupees at risk."""
from app import intake
from app.tms import RateLimiter
from tests.test_console import _conv, ops  # noqa: F401


def test_contact_order_is_last_try_first(store, tms, fake):
    # AWB0001 ₹500 attempt 2, AWB0002 ₹1999 attempt 1, AWB0003 ₹900 attempt 3, AWB0004 ₹900 no attempt number
    fake.ndrs["AWB0001"].update(cod_amount=500, attempt_no=2)
    fake.ndrs["AWB0002"].update(cod_amount=1999, attempt_no=1)
    fake.ndrs["AWB0003"].update(cod_amount=900, attempt_no=3)
    fake.ndrs["AWB0004"].update(cod_amount=900, attempt_no=None)
    intake.poll(store, tms, RateLimiter(limit=1000, sleep=lambda s: None))
    intake.contact_next(store, tms, limit=10)
    order = [r["awb"] for r in store.rows("SELECT awb FROM conversations ORDER BY rowid")]
    mine = [a for a in order if a in ("AWB0001", "AWB0002", "AWB0003", "AWB0004")]
    assert mine == ["AWB0003", "AWB0001", "AWB0002", "AWB0004"]
    import json
    why = {r["awb"]: json.loads(r["detail"])["why"] for r in store.rows("SELECT awb, detail FROM events WHERE kind='contacted'")}
    assert "failed twice" in why["AWB0001"] and "first failures" in why["AWB0002"]


def test_same_tries_ties_go_by_rupees_then_first_seen(store, tms, fake):
    for awb in fake.ndrs:
        fake.ndrs[awb].update(cod_amount=50, attempt_no=1)
    for awb, cod in (("AWB0001", 500), ("AWB0002", 700), ("AWB0003", 700), ("AWB0004", 100)):
        fake.ndrs[awb].update(cod_amount=cod, attempt_no=2)
    intake.poll(store, tms, RateLimiter(limit=1000, sleep=lambda s: None))
    intake.contact_next(store, tms, limit=2)
    first = {r["awb"] for r in store.rows("SELECT awb FROM conversations")}
    assert first == {"AWB0002", "AWB0003"}


def test_console_list_agrees_with_the_contact_order(ops):
    browser, store, tms, fake = ops
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200
    store.change("UPDATE ndrs SET attempt_no=2 WHERE awb='AWB0003'")
    status, rows = browser.call("GET", "/api/console/ndrs?label=live")
    assert rows[0]["awb"] == "AWB0003" and rows[0]["attempt_no"] == 2
