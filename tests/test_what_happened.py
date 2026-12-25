"""Plan item 4: "What happened?" for a disputed booking: one printable card in plain English."""
import json

from app import agent, outbox
from tests.test_console import _conv, judge, ops  # noqa: F401


def login(browser):
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200


def book(store, tms, c, first="kal shaam ko", yes="haan"):
    agent.handle(store, tms, c, first)
    agent.handle(store, tms, c, yes)


def test_no_booking_yet(ops):
    browser, store, tms, fake = ops
    login(browser)
    status, d = browser.call("GET", f"/api/console/conversations/{_conv(store, 'AWB0001')}/what-happened")
    assert status == 200 and d["booked"] is False and "No booking" in d["verdict"]


def test_card_after_a_booking_matches(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert status == 200 and d["booked"] is True
    steps = {s["what"]: s for s in d["steps"]}
    assert steps["Customer wrote"]["text"].startswith("kal shaam ko") and "evening" in steps["Customer wrote"]["text"]
    assert "Reply YES" in steps["What we read back"]["text"] or "YES" in steps["What we read back"]["text"]
    assert steps["Customer's YES"]["text"] == "haan"
    assert "evening" in steps["What we sent to the TMS"]["text"] and "one key" in steps["What we sent to the TMS"]["text"]
    assert "evening" in steps["What the TMS holds now"]["text"]
    assert d["verdict"] == "The booking matches what the customer confirmed."


def test_booked_then_corrected_by_a_person(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    outbox.correct(store, tms, "AWB0001", "2026-12-26", "morning", "customer called", "desk")
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    steps = {s["what"]: s for s in d["steps"]}
    assert "corrected" in steps["Changed after"]["text"].lower() and "customer called" in steps["Changed after"]["text"]
    assert "morning" in steps["What the TMS holds now"]["text"]
    assert d["verdict"] == "The TMS holds what a person corrected it to."


def test_tms_holds_something_else(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    fake.ships["AWB0001"]["next_attempt"] = {"date": "2026-12-28", "slot": "morning"}
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert d["verdict"].startswith("The TMS holds a different slot from what the customer confirmed.")
    assert "outside NDR Rescue" in d["verdict"]
    assert {s["what"]: s for s in d["steps"]}["Changed after"]["text"].startswith("Nobody on our side")


def test_tms_down_says_so(ops, monkeypatch):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    fake.down = True
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert status == 200 and "couldn't read" in {s["what"]: s for s in d["steps"]}["What the TMS holds now"]["text"].lower()
    assert "can't tell" in d["verdict"].lower()


def test_judge_sees_it_masked(judge):
    browser, store, tms, fake = judge
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "kal shaam ko, mera number 98" + "12345670")
    agent.handle(store, tms, c, "haan")
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert status == 200 and ("98" + "12345670") not in json.dumps(d)



def test_after_delivery_the_verdict_is_not_wrong(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    fake.ships["AWB0001"].update(status="DELIVERED", next_attempt=None)
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert d["verdict"].startswith("Delivered.") and "evening" in d["verdict"] and "different" not in d["verdict"]


def test_no_booking_now_other_status(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    fake.ships["AWB0001"].update(status="NDR", next_attempt=None)
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert "can't tell" in d["verdict"].lower() and "status NDR" in d["verdict"]


def test_every_message_that_set_the_plan_is_shown(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    for t in ("tomorrow", "evening", "yes"):
        agent.handle(store, tms, c, t)
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    wrote = [s["text"] for s in d["steps"] if s["what"] == "Customer wrote"]
    assert wrote[0].startswith("tomorrow") and wrote[1].startswith("evening")


def test_pending_write_is_not_called_unsent(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "kal shaam ko")
    fake.down = True
    agent.handle(store, tms, c, "haan")
    fake.down = False
    store.change("UPDATE outbox SET status='pending' WHERE awb='AWB0001'")
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    sent = {s["what"]: s for s in d["steps"]}["What we sent to the TMS"]["text"]
    assert d["booked"] is True and "still being sent" in sent


def test_a_later_stop_is_on_the_card(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    book(store, tms, c)
    agent.handle(store, tms, c, "STOP")
    status, d = browser.call("GET", f"/api/console/conversations/{c}/what-happened")
    assert any(s["what"] == "Later" and "stop" in s["text"] for s in d["steps"])
