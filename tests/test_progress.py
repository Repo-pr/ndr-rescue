"""D2: progress steps per parcel: failed, contacted, replied, agreed, saved in the TMS."""
from app import agent
from tests.test_console import _conv, ops  # noqa: F401

LOGIN = {"password": "right-password"}


def steps(browser, c):
    status, body = browser.call("GET", f"/api/console/conversations/{c}")
    return [(s["step"], s["done"]) for s in body["progress"]]


def test_progress_moves_step_by_step(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, "AWB0001")
    assert steps(browser, c) == [("Failed delivery", True), ("Contacted", True), ("Customer replied", False),
                                 ("Agreed", False), ("Saved in the TMS", False)]
    agent.handle(store, tms, c, "tomorrow evening")
    assert [d for _, d in steps(browser, c)] == [True, True, True, False, False]
    agent.handle(store, tms, c, "yes")
    assert [d for _, d in steps(browser, c)] == [True, True, True, True, True]


def test_a_return_counts_as_agreed_and_saved(ops):  # noqa: F811
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", LOGIN)
    c = _conv(store, "AWB0001")
    agent.handle(store, tms, c, "I don't want it, please return it")
    agent.handle(store, tms, c, "yes")
    assert [d for _, d in steps(browser, c)] == [True, True, True, True, True]
