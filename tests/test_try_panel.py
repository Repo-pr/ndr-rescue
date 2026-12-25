"""Plan item 8: beside the public "try it" chat, show what the courier system got.
Try chats only. No key, tenant or address. "Send my last YES again" never books twice."""
import json
import re

from tests.test_try_chat import call, site  # noqa: F401  (site is a fixture)


def start(server, reason="CUSTOMER_NOT_REACHABLE", lang="en"):
    status, body = call(server, "POST", "/api/try", {"reason": reason, "language": lang})
    assert status == 200
    return body["chat_path"].split("/")[-1]


def panel(server, token):
    return call(server, "GET", f"/api/try/{token}/panel")


def test_panel_shows_the_plan_then_saved_once(site):
    server, store = site
    token = start(server)
    status, p = panel(server, token)
    assert status == 200 and p["step"] == "asked" and p["writes"] == []
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "tomorrow evening, call before coming"})
    status, p = panel(server, token)
    assert p["step"] == "waiting_yes" and "evening" in p["understood"].lower() and "call" in p["understood"].lower()
    assert p["writes"] == []                                 # nothing sent before YES
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    status, p = panel(server, token)
    assert p["step"] == "saved"
    assert len(p["writes"]) == 1 and p["writes"][0]["applied"] == 1 and len(p["writes"][0]["key_end"]) == 4
    assert p["courier"]["next_attempt"]["slot"] == "evening"
    assert "call the customer before coming" in p["courier"]["rider_note"]


def test_yes_again_never_books_twice(site):
    server, store = site
    token = start(server)
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "tomorrow evening"})
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    for _ in range(3):
        status, p = call(server, "POST", f"/api/try/{token}/yes-again", {})
        a = p["again"]
        assert status == 200 and a["outbox"] == "not_sent"            # guard 1: our outbox sends nothing
        assert a["courier_status"] == 200 and a["courier_replayed"]   # guard 2: same key really sent, replayed
        assert a["changed_before"] == a["changed_after"] == 1
    assert p["writes"][0]["applied"] == 1 and len(p["writes"]) == 1


def test_yes_again_before_any_yes_does_nothing(site):
    server, store = site
    token = start(server)
    status, p = call(server, "POST", f"/api/try/{token}/yes-again", {})
    assert status == 200 and p["again"]["result"] == "nothing_yet" and p["writes"] == []


def test_panel_after_stop(site):
    server, store = site
    token = start(server)
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "STOP"})
    status, p = panel(server, token)
    assert p["step"] == "opted_out" and p["courier"]["opted_out"] is True and p["writes"][0]["action"] == "opt-out"


def test_panel_never_leaks_keys_tenant_or_address(site):
    server, store = site
    token = start(server, "ADDRESS_ISSUE")
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "Flat 12, Rose Apartments, near City Mall, 560038"})
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    status, p = panel(server, token)
    text = json.dumps(p)
    key = store.rows("SELECT idem_key, tenant FROM outbox")[0]
    assert key["idem_key"] not in text and key["tenant"] not in text and "try-desk" not in text
    assert not re.search(r"ndr-[0-9a-f]{8,}", text)
    assert "Rose" not in text and "Flat 12" not in text          # the address is shown as "***" only


def test_only_try_chats_have_a_panel(site):
    server, store = site
    token = start(server)
    cid = store.rows("SELECT id FROM conversations")[0]["id"]
    for channel in ("poll", "webhook", "eval", "demo", "sample"):
        store.change("UPDATE conversations SET channel=? WHERE id=?", (channel, cid))
        assert panel(server, token)[0] == 404
        assert call(server, "POST", f"/api/try/{token}/yes-again", {})[0] == 404
    assert panel(server, "not-a-token")[0] == 404


def test_chat_view_says_whether_it_is_a_try_chat(site):
    server, store = site
    token = start(server)
    status, view = call(server, "GET", f"/api/chat/{token}")
    assert view["try"] is True


def test_yes_again_after_a_return_and_a_stop(site):
    server, store = site
    for first, then in (("return it", "yes"), ("STOP", None)):
        token = start(server)
        call(server, "POST", f"/api/chat/{token}/messages", {"text": first})
        if then:
            call(server, "POST", f"/api/chat/{token}/messages", {"text": then})
        status, p = call(server, "POST", f"/api/try/{token}/yes-again", {})
        assert p["again"]["courier_replayed"] and p["again"]["changed_after"] == 1, (first, p)


def test_after_an_address_fix_the_saved_step_stays(site):
    server, store = site
    token = start(server, "ADDRESS_ISSUE")
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "Flat 12, Rose Apartments, near City Mall, 560038"})
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    status, p = panel(server, token)
    assert p["step"] == "saved" and "Now pick a day" in p["hint"]


def test_a_restarted_demo_says_so(site):
    server, store = site
    from app import try_chat
    token = start(server)
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "tomorrow evening"})
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    try_chat._made_up.applied.clear(); try_chat._made_up.ships.clear()
    status, p = panel(server, token)
    assert p["restarted"] is True


def test_dates_read_like_the_chat(site):
    server, store = site
    token = start(server)
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "tomorrow evening"})
    call(server, "POST", f"/api/chat/{token}/messages", {"text": "yes"})
    status, p = panel(server, token)
    assert re.search(r"(Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2} [A-Z][a-z]{2}", p["courier"]["next_attempt"]["words"])
