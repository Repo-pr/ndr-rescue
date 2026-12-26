"""Round 41 EE4 and EE7: one bad record never stops the run; small edges never break a reply."""
import json
from datetime import datetime
import pytest
from app import agent, intake, understand
from app.dates import IST
from app.tms import RateLimiter
from tests.conftest import make_client
from tests.fake_tms import FakeTMS
from tests.test_eval_api import api  # noqa: F401  (fixture)


def _limiter(clock):
    return RateLimiter(limit=1000, clock=clock.now, sleep=clock.sleep)


def test_a_record_with_no_ndr_id_or_awb_does_not_stop_the_poll(store, clock):
    fake = FakeTMS(clock, awbs=10)
    fake.ndrs["AWB0003"]["ndr_id"] = None
    fake.ndrs["AWB0005"]["awb"] = None
    tms = make_client(fake, clock)
    assert intake.poll(store, tms, _limiter(clock)) == 8


def test_a_null_customer_does_not_stop_outreach(store, clock):
    fake = FakeTMS(clock, awbs=5)
    tms = make_client(fake, clock)
    intake.poll(store, tms, _limiter(clock))
    fake.ndrs["AWB0001"]["customer"] = None
    assert intake.contact_next(store, tms, limit=10) == 5
    assert not store.rows("SELECT 1 FROM ndrs WHERE conversation_id='starting'")


def test_a_failing_start_leaves_the_row_for_next_time(store, clock, monkeypatch):
    fake = FakeTMS(clock, awbs=3)
    tms = make_client(fake, clock)
    intake.poll(store, tms, _limiter(clock))
    real = agent.start
    monkeypatch.setattr(agent, "start", lambda s, t, ndr, channel: (_ for _ in ()).throw(RuntimeError())
                        if ndr["awb"] == "AWB0002" else real(s, t, ndr, channel=channel))
    assert intake.contact_next(store, tms, limit=10) == 2
    assert store.rows("SELECT conversation_id FROM ndrs WHERE awb='AWB0002'")[0]["conversation_id"] is None


NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)


@pytest.mark.parametrize("text", ["ＳＴＯＰ", "S\u200bTOP", "\u202eSTOP", "STOP\u2060"])
def test_full_width_and_hidden_characters_still_read_stop(text):
    assert understand.read(text, NOW).get("stop"), repr(text)


@pytest.mark.parametrize("text", ["ＹＥＳ", "Y\u200bES"])
def test_full_width_and_hidden_characters_still_read_yes(text):
    assert understand.read(text, NOW).get("yes"), repr(text)


def test_hindi_joiners_are_kept():
    assert understand.read("कल शाम", NOW).get("slot") == "evening"


def test_a_prepaid_parcel_never_gets_a_cash_opening(store, tms, fake):
    fake.ndrs["AWB0001"].update(reason_code="COD_NOT_READY", cod_amount=None)
    _, first = agent.start(store, tms, tms.ndr("AWB0001"))
    assert "Rs  " not in first[0].en and "cash on delivery" not in first[0].en


def test_an_empty_brand_never_says_your_your(store, tms, fake):
    fake.ndrs["AWB0001"]["brand"] = ""
    _, first = agent.start(store, tms, tms.ndr("AWB0001"))
    assert "your your" not in first[0].en


def test_a_very_long_name_is_cut(store, tms, fake):
    fake.ndrs["AWB0001"]["customer"]["name"] = "A" * 3000
    _, first = agent.start(store, tms, tms.ndr("AWB0001"))
    assert len(first[0]) < 600


def test_deeply_nested_json_is_a_422(api):  # noqa: F811
    server, _ = api
    body = "[" * 5000 + "]" * 5000
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/eval/conversations", data=body.encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req)
        status = 200
    except urllib.error.HTTPError as e:
        status = e.code
    assert status == 422


def test_a_key_with_a_line_break_is_refused_cleanly(api):  # noqa: F811
    server, _ = api
    status, _ = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": "tms_tes\nter"})
    assert status == 401
    status, body = server.post("/api/eval/conversations", {"awb": "AWB0001", "tms_api_key": " tms_tester "})
    assert status == 200
