"""Feature D: today's report for the desk lead, per brand, read only, and a CSV that a spreadsheet can't run."""
from app.routes import console
from tests.test_console import ops, _conv  # noqa: F401  (the fixture)
from tests.test_after_booking import send


def test_report_needs_login(ops):
    browser, *_ = ops
    assert browser.call("GET", "/api/console/report")[0] == 401


def test_report_counts_today_by_brand(ops):
    browser, store, tms, fake = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    c = _conv(store, "AWB0001")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    status, rep = browser.call("GET", "/api/console/report?label=live")
    assert status == 200 and rep["rows"], rep
    total = {k: sum(r[k] for r in rep["rows"]) for k in ("contacted", "rescued")}
    assert total == {"contacted": 4, "rescued": 1}
    text = str(rep)
    assert "Test" not in text and "98" not in text.replace("1998", "")    # no names or phone digits


def test_report_rejects_a_bad_day(ops):
    browser, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    assert browser.call("GET", "/api/console/report?day=yesterday")[0] == 400


def test_csv_downloads_with_a_header(ops):
    browser, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    with browser.opener.open(f"http://127.0.0.1:{browser.port}/api/console/report.csv?label=live", timeout=30) as resp:
        body = resp.read().decode()
        assert resp.headers["Content-Type"].startswith("text/csv")
    assert body.lstrip("\ufeff").splitlines()[0].startswith("Brand,Contacted,Rescued")


def test_csv_cells_never_start_a_formula():
    for bad in ("=HYPERLINK(1)", "+1", "-2", "@SUM(A1)", "\tx"):
        assert console._cell(bad).startswith("'")
    assert console._cell("Plum") == "Plum" and console._cell(3) == "3"


def test_report_checks_the_day_and_the_tab(ops):
    browser, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    assert browser.call("GET", "/api/console/report?day=2026-02-30")[0] == 400
    assert browser.call("GET", "/api/console/report?label=evil")[0] == 400
    assert browser.call("GET", "/api/console/report?day=2026-12-23")[0] == 200


def test_csv_starts_with_a_byte_order_mark(ops):
    browser, *_ = ops
    browser.call("POST", "/api/console/login", {"password": "right-password"})
    with browser.opener.open(f"http://127.0.0.1:{browser.port}/api/console/report.csv?label=live", timeout=30) as resp:
        assert resp.read().startswith("\ufeff".encode())
