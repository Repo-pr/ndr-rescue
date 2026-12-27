"""Customer chat page, brand settings and the AI model's limits."""
import json
import time
import urllib.request

import pytest

from app import agent, ai, brands, config, intake
from app.db import Store
from app.main import create_app
from tests.conftest import make_client
from tests.fake_tms import FakeClock, FakeTMS
from tests.test_console import Browser
from tests.test_eval_api import Server


def _start(store, tms, awb="AWB0001", channel="chat"):
    conv, _ = agent.start(store, tms, tms.ndr(awb), channel=channel)
    return agent.load(store, conv)


# ---------------------------------------------------------------- chat page
@pytest.fixture
def site():
    clock = FakeClock()
    fake = FakeTMS(clock, awbs=3)
    store = Store(":memory:")
    tms = make_client(fake, clock)
    server = Server(create_app(store=store, make_tms=lambda key: tms, run_jobs=False))
    yield Browser(server.port), store, tms, fake
    server.stop()


def test_chat_link_is_long_random_and_eval_chats_have_none(store, tms):
    a, b = _start(store, tms), _start(store, tms, "AWB0002")
    assert len(a["chat_token"]) >= 30 and a["chat_token"] != b["chat_token"]
    assert _start(store, tms, "AWB0003", channel="eval")["chat_token"] is None


def test_customer_books_through_the_chat_page(site):
    browser, store, tms, fake = site
    conv = _start(store, tms)
    status, view = browser.call("GET", f"/api/chat/{conv['chat_token']}")
    assert status == 200 and view["messages"][0]["from"] == "us"
    browser.call("POST", f"/api/chat/{conv['chat_token']}/messages", {"text": "tomorrow evening"})
    status, view = browser.call("POST", f"/api/chat/{conv['chat_token']}/messages", {"text": "yes"})
    assert status == 200 and fake.bookings("AWB0001") == 1
    page = json.dumps(view)
    assert "note" not in page and tms.key not in page and "why" not in page   # customers never see our notes


def test_wrong_chat_link_is_404_and_page_loads(site):
    browser, store, tms, _ = site
    assert browser.call("GET", "/api/chat/not-a-real-token")[0] == 404
    with urllib.request.urlopen(f"http://127.0.0.1:{browser.port}/c/anything", timeout=10) as r:
        assert b"Delivery chat" in r.read()


def test_chat_message_limits(site):
    browser, store, tms, _ = site
    token = _start(store, tms)["chat_token"]
    assert browser.call("POST", f"/api/chat/{token}/messages", {"text": "x" * 501})[0] == 422
    codes = [browser.call("POST", f"/api/chat/{token}/messages", {"text": "hello?"})[0] for _ in range(22)]
    assert 429 in codes


def test_person_reply_shows_on_the_chat_page(site):
    browser, store, tms, _ = site
    conv = _start(store, tms)
    agent.add_message(store, conv["id"], "person", "Hi, this is Asha from the delivery team.", "ops")
    _, view = browser.call("GET", f"/api/chat/{conv['chat_token']}")
    assert view["messages"][-1] == {"from": "us", "text": "Hi, this is Asha from the delivery team.",
                                    "at": view["messages"][-1]["at"]}


# ---------------------------------------------------------------- brands
def test_brand_settings_are_checked(store):
    assert brands.save(store, "Plum", "loud", ["reattempt"], ["en"])
    assert brands.save(store, "Plum", "formal", ["rto"], ["en"])                 # re-attempt must stay
    assert brands.save(store, "Plum", "formal", ["reattempt", "delete"], ["en"])
    assert brands.save(store, "Plum", "formal", ["reattempt"], ["en", "fr"])
    assert brands.save(store, "Plum", "formal", ["reattempt"], ["en", "hi"]) is None
    assert brands.get(store, "Plum")["tone"] == "formal"


def test_formal_brand_gets_a_formal_greeting(store, tms):
    brands.save(store, "Plum", "formal", brands.ACTIONS, brands.LANGUAGES)
    msgs = store.rows("SELECT text FROM messages WHERE conversation_id=?", (_start(store, tms)["id"],))
    assert msgs[0]["text"].startswith("Dear Ravi")


def test_language_the_brand_does_not_allow_falls_back_to_english(store, tms):
    brands.save(store, "Plum", "friendly", brands.ACTIONS, ["en", "hi"])
    conv = _start(store, tms)
    replies = agent.handle(store, tms, conv["id"], "நாளை மாலை")                 # Tamil
    assert replies and all(ord(ch) < 0x0B80 or ord(ch) > 0x0BFF for ch in replies[0])


def test_action_the_brand_does_not_allow_goes_to_a_person(store, tms, fake):
    brands.save(store, "Plum", "friendly", ["reattempt", "address"], brands.LANGUAGES)
    conv = _start(store, tms)
    agent.handle(store, tms, conv["id"], "I don't want it, return it")
    assert agent.load(store, conv["id"])["state"] == "human"
    assert fake.ships["AWB0001"]["status"] != "RTO_CONFIRMED"


# ---------------------------------------------------------------- AI model
@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")


def test_mask_removes_digits_links_emails_and_name():
    out = ai.mask("Ravi here, call 0123456789 or ravi@x.com, see https://x.in/a", "Ravi")
    assert "0123" not in out and "@" not in out and "http" not in out and "Ravi" not in out


@pytest.mark.parametrize("text", ["flat 4b near metro", "House 12 is mine", "मेरा पता बदल गया", "pin 110016 hai"])
def test_messages_that_may_hold_an_address_never_reach_the_ai(store, tms, with_key, text):
    sent = []
    assert ai.label(store, {"id": "c"}, text, post=lambda p: sent.append(p) or ("unclear", (1, 1))) is None
    assert sent == []


def test_no_key_means_no_ai_call(store, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    sent = []
    assert ai.label(store, {"id": "c"}, "something odd", post=lambda p: sent.append(p) or ("abuse", (1, 1))) is None
    assert sent == []


def test_ai_answer_outside_the_list_counts_as_unclear(store, with_key):
    assert ai.label(store, {"id": "c"}, "something odd", post=lambda p: ("Book it for Friday!", (5, 3))) == "unclear"
    assert store.rows("SELECT label, input_tokens FROM ai_calls")[0] == {"label": "unclear", "input_tokens": 5}


def test_ai_timeout_or_error_falls_back_to_rules(store, tms, with_key, monkeypatch):
    def slow(prompt):
        raise TimeoutError
    monkeypatch.setattr(ai, "_gemini", slow)
    conv = _start(store, tms)
    replies = agent.handle(store, tms, conv["id"], "kuch samajh nahi aaya yaar")
    assert replies                                                   # the rules' answer still comes
    assert store.rows("SELECT label FROM ai_calls")[0]["label"] == "timeout"


def test_ai_label_never_writes_without_yes(store, tms, fake, with_key, monkeypatch):
    monkeypatch.setattr(ai, "_gemini", lambda prompt: ("return_request", (10, 2)))
    conv = _start(store, tms)
    agent.handle(store, tms, conv["id"], "bas karo yaar, mujhe nahi lena")
    c = agent.load(store, conv["id"])
    assert c["state"] == "confirm" and c["plan"] == {"action": "rto"}
    assert fake.writes_sent() == 0                                   # nothing written yet
    note = store.rows("SELECT note FROM messages WHERE sender='agent' ORDER BY id DESC LIMIT 1")[0]["note"]
    assert "AI model labelled it return_request" in note


def test_ai_prompt_carries_masked_text_only(store, tms, with_key, monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "_gemini", lambda prompt: seen.append(prompt) or ("unclear", (1, 1)))
    conv = _start(store, tms)
    agent.handle(store, tms, conv["id"], "Ravi bol raha hoon, kya scene hai bhai")
    assert seen and "Ravi" not in seen[0]


# ---------------------------------------------------------------- failure lab
def test_failure_lab_books_each_parcel_exactly_once(store, clock):
    from app import lab
    fake = FakeTMS(clock, awbs=0, lose_rate=0.4, fail_rate=0.1, seed=7)
    plain_fake = fake                                   # same TMS; the lab's "broken" client loses replies
    broken = make_client(fake, clock)
    plain = make_client(plain_fake, clock)
    real_lose = fake.lose_rate

    class Plain:
        """Reads and parcel-making go through without loss."""
        def __getattr__(self, name):
            value = getattr(plain, name)
            if not callable(value):
                return value

            def call(*a, **k):
                fake.lose_rate, fake.fail_rate = 0.0, 0.0
                try:
                    return getattr(plain, name)(*a, **k)
                finally:
                    fake.lose_rate, fake.fail_rate = real_lose, 0.1
            return call
    counts = {"lost_after_saved": 0, "failed_before_sending": 0}
    lab._run(store, Plain(), broken, counts, parcels=8, copies=3)
    assert lab.LAST["state"] == "done"
    assert lab.LAST["double_bookings"] == 0 and lab.LAST["not_booked"] == 0, lab.LAST
    assert all(n == 1 for n in lab.LAST["bookings"].values()) and len(lab.LAST["bookings"]) == 8


def _lab_clients(store, clock, fake):
    from app import lab
    lab.LAST.clear()                                     # run() clears it; these tests call _run directly
    return make_client(fake, clock), make_client(fake, clock)


def test_failure_lab_never_passes_with_nothing_tested(store, clock):
    from app import lab
    fake = FakeTMS(clock, awbs=0)
    plain, broken = _lab_clients(store, clock, fake)
    fake.down = True                                     # the sandbox makes no parcels
    lab._run(store, plain, broken, {"lost_after_saved": 0, "failed_before_sending": 0}, parcels=6, copies=3)
    assert lab.LAST["state"] == "failed" and "nothing was tested" in lab.LAST["error"]
    assert "double_bookings" not in lab.LAST


def test_failure_lab_says_when_it_tested_fewer(store, clock):
    from app import lab
    fake = FakeTMS(clock, awbs=0)
    plain, broken = _lab_clients(store, clock, fake)
    made = {"n": 0}
    real = fake.__call__

    def three_then_down(method, url, headers, body, timeout):
        if method == "POST" and url.endswith("/v1/sandbox/ndr"):
            made["n"] += 1
            if made["n"] > 3:
                return 500, {}, {"error": {"code": "INTERNAL"}}
        return real(method, url, headers, body, timeout)
    plain.transport = three_then_down
    lab._run(store, plain, broken, {"lost_after_saved": 0, "failed_before_sending": 0}, parcels=6, copies=3)
    assert lab.LAST["state"] == "done" and lab.LAST["tested"] == 3 and lab.LAST["asked_for"] == 6


def test_failure_lab_unreadable_history_is_not_a_zero(store, clock):
    from app import lab
    fake = FakeTMS(clock, awbs=0)
    plain, broken = _lab_clients(store, clock, fake)
    real = fake.__call__

    def no_reads(method, url, headers, body, timeout):
        if method == "GET" and "/v1/shipments/" in url:
            return 500, {}, {"error": {"code": "INTERNAL"}}
        return real(method, url, headers, body, timeout)
    plain.transport = no_reads
    lab._run(store, plain, broken, {"lost_after_saved": 0, "failed_before_sending": 0}, parcels=4, copies=2)
    assert lab.LAST["state"] == "failed" and lab.LAST["bookings"] == {} and len(lab.LAST["unread"]) == 4


def test_ai_calls_have_a_daily_cap(store, monkeypatch):
    from app import ai, config
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "AI_CALLS_PER_DAY", 3)
    sent = []
    for _ in range(5):
        ai.label(store, {"id": "c"}, "something odd", post=lambda p: sent.append(p) or ("unclear", (1, 1)))
    assert len(sent) == 3                          # past the cap the rules answer alone
    assert store.rows("SELECT COUNT(*) n FROM ai_calls")[0]["n"] == 3


def test_public_chats_have_their_own_ai_cap(store, monkeypatch):
    from app import ai, config
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "AI_CALLS_PER_DAY", 3)
    monkeypatch.setattr(config, "AI_CALLS_PER_DAY_PUBLIC", 2)
    sent = []
    post = lambda p: sent.append(p) or ("unclear", (1, 1))
    for _ in range(5):
        ai.label(store, {"id": "t", "channel": "try"}, "something odd", post=post)
    assert len(sent) == 2                          # strangers stop at their own cap
    for _ in range(5):
        ai.label(store, {"id": "e", "channel": "eval"}, "something odd", post=post)
    assert len(sent) == 5                          # the tester's chats still get their full 3
