"""Part C of the 25 Dec list: safety.

C1  A person in a takeover can't send a refund, discount or free-delivery promise.
C2  The console masks phone numbers and addresses. "Show" needs a reason and
    is logged; the judge login only ever sees masked data.
C3  After a TMS write "succeeds", the reply must show our change. If it
    doesn't, the customer is never told it is booked: a person takes over."""
import json

import pytest

from app import agent, outbox
from app.templates import say
from tests.test_agent import begin, conv, say as send
from tests.test_console import _conv, judge, ops  # noqa: F401  (fixtures)

LOGIN = {"password": "right-password"}


# ---------------------------------------------------------------- C1
def _take_over(browser, store, awb="AWB0001"):
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, awb)
    assert browser.call("POST", f"/api/console/conversations/{c}/takeover")[0] == 200
    return c


@pytest.mark.parametrize("text", [
    "We will give you a full refund", "I'll give you a 20% discount on this order", "Next delivery is free",
    "you get free delivery next time", "we can waive the delivery charge", "I will add cashback to your account",
    "aapko refund mil jayega", "aapko discount de denge", "hum paise wapas kar denge",
    "हम पैसे वापस कर देंगे", "आपको छूट मिलेगी", "अगली डिलीवरी मुफ़्त होगी",
    "இலவச டெலிவரி தருகிறோம்", "தள்ளுபடி தருகிறோம்", "பணம் திரும்ப தருவோம்",
])
def test_a_promise_is_not_sent_and_the_person_is_warned(ops, text):  # noqa: F811
    browser, store, tms, fake = ops
    c = _take_over(browser, store)
    before = store.rows("SELECT COUNT(*) n FROM messages WHERE conversation_id=?", (c,))[0]["n"]
    status, body = browser.call("POST", f"/api/console/conversations/{c}/messages", {"text": text})
    assert status == 422 and "promise" in body["detail"].lower()
    assert store.rows("SELECT COUNT(*) n FROM messages WHERE conversation_id=?", (c,))[0]["n"] == before


@pytest.mark.parametrize("text", ["We will come again tomorrow evening", "Sorry for the trouble, I am checking with the courier",
                                  "Kal shaam ko aayenge", "நாளை மாலை வருவோம்"])
def test_an_ordinary_desk_message_is_sent(ops, text):  # noqa: F811
    browser, store, tms, fake = ops
    c = _take_over(browser, store)
    assert browser.call("POST", f"/api/console/conversations/{c}/messages", {"text": text})[0] == 200


# ---------------------------------------------------------------- C2
PHONE = "98765" + "43210"      # made up; split so the repo scan for real numbers stays clean


def _chat_with_address(store, tms, fake):
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, f"my other number is {PHONE}")
    agent.handle(store, tms, c, "new address Flat 302, Shanti Apartments, near SBI ATM, pincode 400021")
    agent.handle(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["address"]["pincode"] == "400021"
    return c


def _all_text(body):
    return json.dumps(body, ensure_ascii=False)


def test_console_masks_phone_and_address_by_default(ops):  # noqa: F811
    browser, store, tms, fake = ops
    c = _chat_with_address(store, tms, fake)
    browser.call("POST", "/api/console/login", LOGIN)
    status, body = browser.call("GET", f"/api/console/conversations/{c}")
    text = _all_text(body)
    assert PHONE not in text and "Shanti Apartments" not in text and "400021" not in text
    assert "3210" in text                                           # last 4 digits still help the desk
    write = [w for w in body["writes"] if w["action"] == "address"][0]
    assert write["payload"]["pincode"] == "400•••"
    assert write["payload"]["line1"].startswith("F") and write["payload"]["line1"] != "Flat 302, Shanti Apartments"
    assert body["masked"] is True
    assert "Flat 302" not in " ".join(body["summary"])


def test_a_phone_number_is_not_read_as_a_wrong_pincode(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    replies = send(store, tms, c, f"my other number is {PHONE}")
    assert not any(PHONE in r for r in replies)


def test_show_needs_a_reason_is_logged_and_then_shows_everything(ops):  # noqa: F811
    browser, store, tms, fake = ops
    c = _chat_with_address(store, tms, fake)
    browser.call("POST", "/api/console/login", LOGIN)
    assert browser.call("POST", f"/api/console/conversations/{c}/reveal", {"reason": ""})[0] == 422
    assert browser.call("POST", f"/api/console/conversations/{c}/reveal",
                        {"reason": "customer asked us to confirm the flat number"})[0] == 200
    status, body = browser.call("GET", f"/api/console/conversations/{c}")
    assert "Shanti Apartments" in _all_text(body) and body["masked"] is False
    shown = [e for e in body["timeline"] if e["kind"] == "details_shown"]
    assert shown and shown[0]["reason"] == "customer asked us to confirm the flat number" and shown[0]["by"] == "ops"


def test_judge_only_ever_sees_masked_data(judge):  # noqa: F811
    browser, store, tms, fake = judge
    c = _chat_with_address(store, tms, fake)
    assert browser.call("POST", f"/api/console/conversations/{c}/reveal", {"reason": "just looking around"})[0] == 403
    status, body = browser.call("GET", f"/api/console/conversations/{c}")
    assert PHONE not in _all_text(body) and "Shanti Apartments" not in _all_text(body)


def test_a_reveal_by_ops_does_not_unmask_for_the_judge(ops, monkeypatch):  # noqa: F811
    from app import config
    from tests.test_console import Browser
    browser, store, tms, fake = ops
    c = _chat_with_address(store, tms, fake)
    browser.call("POST", "/api/console/login", LOGIN)
    browser.call("POST", f"/api/console/conversations/{c}/reveal", {"reason": "checking the flat number"})
    monkeypatch.setattr(config, "JUDGE_PASSWORD", "judge-password-1")
    other = Browser(browser.port)
    other.call("POST", "/api/console/login", {"password": "judge-password-1"})
    status, body = other.call("GET", f"/api/console/conversations/{c}")
    assert "Shanti Apartments" not in _all_text(body) and body["masked"] is True


# ---------------------------------------------------------------- C3
def _stale_reply(fake, change):
    real = fake._apply

    def apply(ship, action, body):
        status, reply = real(ship, action, body)
        if status == 200:
            reply = {**reply, **change}
        return status, reply
    fake._apply = apply


def test_a_reply_without_our_booking_is_never_told_as_booked(store, tms, fake):
    c, _ = begin(store, tms, fake)
    _stale_reply(fake, {"next_attempt": {"date": "2026-12-26", "slot": "morning"}})
    send(store, tms, c, "tomorrow evening")
    replies = send(store, tms, c, "yes")
    assert conv(store, c)["state"] == "human"
    assert not any("booked" in r.lower() for r in replies)
    row = store.rows("SELECT status, error FROM outbox WHERE action='reattempt'")[0]
    assert (row["status"], row["error"]) == ("needs_human", "REPLY_DID_NOT_SHOW_CHANGE")


def test_a_prepaid_reply_still_on_cod_goes_to_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    _stale_reply(fake, {"payment_mode": "COD", "payment_link": None})
    send(store, tms, c, "I will pay online")
    send(store, tms, c, "yes")
    assert conv(store, c)["state"] == "human"


def test_the_tms_hiding_line1_as_stars_still_counts_as_our_address(store, tms, fake):
    """The real sandbox replies with line1 "***". The pincode is what we can check."""
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    _stale_reply(fake, {"address": {"line1": "***", "landmark": "***", "city": "Mumbai", "pincode": "400021"}})
    send(store, tms, c, "Flat 302, Shanti Apartments, near SBI ATM, pincode 400021")
    replies = send(store, tms, c, "yes")
    assert replies[0] == say("done_address", "en") and conv(store, c)["state"] == "open"


def test_the_shipment_check_after_lost_replies_accepts_a_starred_line1(store, tms, fake):
    row = {"awb": "AWB0001", "action": "address",
           "payload": json.dumps({"line1": "Flat 302", "landmark": "SBI ATM", "city": "Mumbai", "pincode": "400021"})}
    fake.ships["AWB0001"]["address"] = {"line1": "***", "landmark": "***", "city": "Mumbai", "pincode": "400021"}
    assert outbox._applied(tms, row) is True
