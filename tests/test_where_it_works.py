"""Plan item 7: where it works and where it doesn't. Rescued out of contacted by language and reason,
as "3 of 4", and the last 20 messages the agent did not understand, masked, each linked to its chat."""
import json

from app import agent
from tests.test_console import _conv, judge, ops  # noqa: F401


def login(browser):
    assert browser.call("POST", "/api/console/login", {"password": "right-password"})[0] == 200


def test_rescued_by_language_and_reason(ops):
    browser, store, tms, fake = ops
    login(browser)
    c1, c2 = _conv(store, "AWB0001"), _conv(store, "AWB0002")
    store.change("UPDATE conversations SET lang='hi' WHERE id IN (?, ?)", (c1, c2))
    agent.handle(store, tms, c1, "कल शाम")
    agent.handle(store, tms, c1, "हाँ")
    status, d = browser.call("GET", "/api/console/where-it-works?label=live")
    assert status == 200
    hi = next(r for r in d["by_language"] if r["name"] == "Hindi")
    assert hi["rescued"] == 1 and hi["contacted"] == 2 and hi["text"] == "1 of 2"
    assert all("%" not in r["text"] for r in d["by_language"] + d["by_reason"])


def test_not_understood_list_is_masked_and_linked(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "zzqq mera number 98" + "12345670 hai")
    status, d = browser.call("GET", "/api/console/where-it-works?label=live")
    row = d["not_understood"][0]
    assert row["conversation_id"] == c and ("98" + "12345670") not in json.dumps(d)
    assert row["awb"] == "AWB0001"


def test_only_truly_not_understood_messages_are_listed(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "zzzz qqqq")
    agent.handle(store, tms, c, "2")                         # a menu choice: understood after the decision
    status, d = browser.call("GET", "/api/console/where-it-works?label=live")
    assert [r["text"] for r in d["not_understood"]] == ["zzzz qqqq"]


def test_labels_are_kept_apart(ops):
    browser, store, tms, fake = ops
    login(browser)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "zzzz qqqq")
    status, d = browser.call("GET", "/api/console/where-it-works?label=sample")
    assert all(r["awb"] != "AWB0001" for r in d["not_understood"])


def test_judge_sees_it_masked(judge):
    browser, store, tms, fake = judge
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "zzqq flat 12 rose apartments 560038")
    status, d = browser.call("GET", "/api/console/where-it-works?label=live")
    assert status == 200 and "560038" not in json.dumps(d) and "rose" not in json.dumps(d).lower()


def test_names_emails_and_links_are_masked(judge):
    browser, store, tms, fake = judge
    c = _conv(store, "AWB0001")
    for t in ("qwop my name is Zubeda Qureshi", "flim flam zubeda@example.com", "blorp https://x.example/a?tok=SECRET1"):
        agent.handle(store, tms, c, t)
    status, d = browser.call("GET", "/api/console/where-it-works?label=live")
    blob = json.dumps(d)
    assert "Qureshi" not in blob and "zubeda@example.com" not in blob and "SECRET1" not in blob
    status, chat = browser.call("GET", f"/api/console/conversations/{c}")
    blob = json.dumps(chat["messages"])
    assert "Qureshi" not in blob and "zubeda@example.com" not in blob and "SECRET1" not in blob


def test_an_empty_tab_has_nothing_to_show(ops):
    browser, store, tms, fake = ops
    login(browser)
    status, d = browser.call("GET", "/api/console/where-it-works?label=tester")
    assert d["customer_messages"] == 0 and d["not_understood"] == []
