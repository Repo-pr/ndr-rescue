"""D1: "Compare with the TMS": the live TMS record beside ours, differences marked."""
from tests.test_console import _conv, judge, ops  # noqa: F401  (fixtures)

LOGIN = {"password": "right-password"}


def _booked(browser, store, tms):
    from app import agent
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "tomorrow evening")
    agent.handle(store, tms, c, "yes")
    browser.call("POST", "/api/console/login", LOGIN)
    return c


def test_after_a_booking_everything_matches(ops):  # noqa: F811
    browser, store, tms, fake = ops
    c = _booked(browser, store, tms)
    status, body = browser.call("GET", f"/api/console/conversations/{c}/compare")
    assert status == 200 and body["ok"] is True
    rows = {r["what"]: r for r in body["rows"]}
    assert rows["Next delivery"]["same"] is True
    assert body["differences"] == 0


def test_a_change_made_in_the_tms_behind_our_back_is_marked(ops):  # noqa: F811
    browser, store, tms, fake = ops
    c = _booked(browser, store, tms)
    fake.ships["AWB0001"]["next_attempt"] = {"date": "2026-12-26", "slot": "morning"}
    fake.ships["AWB0001"]["payment_mode"] = "PREPAID_PENDING"
    status, body = browser.call("GET", f"/api/console/conversations/{c}/compare")
    rows = {r["what"]: r for r in body["rows"]}
    assert rows["Next delivery"]["same"] is False
    assert rows["Payment"]["same"] is False
    assert body["differences"] == 2


def test_compare_shows_a_masked_pincode_and_never_line1(ops):  # noqa: F811
    from app import agent
    browser, store, tms, fake = ops
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "new address is Flat 302, Shanti Apartments, near SBI ATM, pincode 400021")
    agent.handle(store, tms, c, "yes")
    browser.call("POST", "/api/console/login", LOGIN)
    status, body = browser.call("GET", f"/api/console/conversations/{c}/compare")
    text = str(body)
    assert "400021" not in text and "Shanti" not in text and "400•••" in text
    assert {r["what"]: r for r in body["rows"]}["Pincode"]["same"] is True


def test_when_the_tms_is_down_we_say_so(ops):  # noqa: F811
    browser, store, tms, fake = ops
    c = _booked(browser, store, tms)
    fake.down = True
    status, body = browser.call("GET", f"/api/console/conversations/{c}/compare")
    assert status == 200 and body["ok"] is False and "TMS" in body["error"]


def test_the_judge_can_compare_too(judge):  # noqa: F811
    browser, store, tms, fake = judge
    assert browser.call("GET", f"/api/console/conversations/{_conv(store, 'AWB0001')}/compare")[0] == 200
