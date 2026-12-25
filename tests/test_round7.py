"""Round 7 (26 Dec): every question owns the next yes; a crash keeps STOP and YES on our side;
small corrections never replace the whole address line."""
import pytest

from app import agent, outbox
from tests.test_agent import begin, conv, say as send


def _opted(fake):
    return bool(fake.ships["AWB0001"].get("opted_out"))


# ---- R7-1: a yes to "Should we stop messaging you?" opts out, never books or returns
@pytest.mark.parametrize("lang,plan_msg,complaint,yes", [
    ("en", "return it", "this is spam", "yes"),
    ("en", "tomorrow evening", "kindly do not send further messages", "yes"),
    ("hinglish", "return kar do", "messages se pareshan hoon", "haan"),
    ("hi", "कल शाम", "मैसेज से परेशान हूँ, नहीं चाहिए", "हाँ"),
    ("ta", "நாளை மாலை", "மெசேஜ் தொல்லை, வேண்டாம்", "ஆம்"),
])
def test_yes_to_our_stop_question_opts_out(store, tms, fake, lang, plan_msg, complaint, yes):
    c, _ = begin(store, tms, fake, lang=lang, reason="CUSTOMER_REFUSED")
    send(store, tms, c, plan_msg)
    reply = send(store, tms, c, complaint)
    assert "STOP" in reply[0], reply
    send(store, tms, c, yes)
    assert _opted(fake)
    assert fake.bookings("AWB0001") == 0 and fake.ships["AWB0001"]["status"] != "RTO_CONFIRMED"


def test_no_to_our_stop_question_reads_the_plan_back(store, tms, fake):
    c, _ = begin(store, tms, fake)
    first = send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "no messages tomorrow please, I'm in a meeting")
    reply = send(store, tms, c, "no")
    assert not _opted(fake) and fake.writes_sent() == 0
    assert first[0] in reply, reply


def test_yes_to_our_stop_question_with_no_plan_opts_out(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "no messages tomorrow please, I'm in a meeting")
    send(store, tms, c, "yes")
    assert _opted(fake)


def test_something_else_after_our_stop_question_is_read_as_usual(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "no messages tomorrow please, I'm in a meeting")
    send(store, tms, c, "day after tomorrow evening")
    assert conv(store, c)["plan"].get("action") == "reattempt" and not _opted(fake)


# ---- R7-2: a crash after the decision keeps it on our side
def test_a_crash_during_stop_keeps_the_opt_out(store, tms, fake, monkeypatch):
    c, _ = begin(store, tms, fake)
    monkeypatch.setattr(outbox, "write", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("server stopped")))
    with pytest.raises(RuntimeError):
        send(store, tms, c, "STOP")
    assert store.rows("SELECT 1 FROM opt_outs WHERE awb='AWB0001'")
    assert conv(store, c)["state"] == "opted_out"


def test_a_crash_during_a_yes_leaves_the_chat_processing(store, tms, fake, monkeypatch):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    monkeypatch.setattr(outbox, "write", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("server stopped")))
    with pytest.raises(RuntimeError):
        send(store, tms, c, "yes")
    assert conv(store, c)["state"] == "processing"           # follow_up tells them once the write is done


# ---- R7-3: small corrections ask for the full line
def _readback(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "Flat 7, Lake Road, near Metro Mall, 560038")
    assert conv(store, c)["state"] == "confirm"
    return c


@pytest.mark.parametrize("text", ["no, Flat 9", "2nd floor", "yes but Flat 9", "flat number is 9 not 7"])
def test_a_short_correction_asks_for_the_full_line(store, tms, fake, text):
    c = _readback(store, tms, fake)
    reply = send(store, tms, c, text)
    assert fake.writes_sent() == 0
    assert any("full address line" in r for r in reply), reply
    send(store, tms, c, "yes")
    assert fake.writes_sent() == 0                           # nothing saved until the full line comes


def test_a_full_line_correction_is_read_back(store, tms, fake):
    c = _readback(store, tms, fake)
    reply = send(store, tms, c, "Flat 9, Lake Road")
    assert "Flat 9, Lake Road" in reply[-1]
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["address"]["line1"] == "Flat 9, Lake Road"


def test_a_complaint_is_never_saved_as_the_address(store, tms, fake):
    c = _readback(store, tms, fake)
    send(store, tms, c, "yes, 3 times he did not come")
    line1 = (conv(store, c)["plan"] or {}).get("line1") or fake.ships["AWB0001"]["address"]["line1"]
    assert "times" not in line1


def test_yes_with_a_time_saves_the_address(store, tms, fake):
    c = _readback(store, tms, fake)
    send(store, tms, c, "yes come after 6")
    assert fake.ships["AWB0001"]["address"]["line1"] == "Flat 7, Lake Road"
