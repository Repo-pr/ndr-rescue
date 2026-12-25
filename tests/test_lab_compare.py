"""D4: the failure lab's side-by-side run, on a pretend TMS only."""
from tests.test_console import ops  # noqa: F401
from app import lab_compare


def test_the_simple_retry_double_books_and_ours_books_each_parcel_once():
    r = lab_compare.run(parcels=6, copies=3, seed=7)
    assert r["simple_retry"]["double_bookings"] >= 1
    assert all(n == 1 for n in r["ours"]["bookings"].values())


def test_both_sides_meet_the_same_failures():
    awbs = ["A", "B"]
    fates = lab_compare.make_fates(awbs, seed=3)
    assert fates == lab_compare.make_fates(awbs, seed=3)          # one fixed list, used by both


def test_it_never_calls_the_real_tms(monkeypatch):
    from app import tms
    def boom(*a, **k):
        raise AssertionError("the lab comparison must not use the network")
    monkeypatch.setattr(tms, "urllib_transport", boom)
    lab_compare.run(parcels=3, copies=2, seed=1)


def test_many_seeds_ours_never_double_books():
    for seed in range(30):
        r = lab_compare.run(parcels=5, copies=3, seed=seed)
        assert r["ours"]["double_bookings"] == 0 and r["ours"]["not_booked"] == 0, seed


def test_console_runs_it_for_any_login(ops):  # noqa: F811
    browser, store, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    status, body = browser.call("POST", "/api/console/lab/compare")
    assert status == 200 and body["ours"]["double_bookings"] == 0
    awbs = [r["awb"] for r in store.rows("SELECT awb FROM outbox")]
    assert not any(a.startswith("PRETEND") for a in awbs)              # its writes live in memory only
