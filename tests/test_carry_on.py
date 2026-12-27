"""A chat we handed over only because we were unsure carries on when the customer says something clear.
Found on the live site: the AI model read "hello, kaun?" as "wants a person", and every later message was ignored."""
from datetime import datetime, timedelta

import pytest

from app import agent, ai, config, dates, privacy, sample_desk
from app.db import Store
from tests.test_final_review import NOW, chat


@pytest.mark.parametrize("label", [None, *ai.LABELS])
def test_hello_kaun_never_reaches_the_ai(monkeypatch, label):
    monkeypatch.setattr(ai, "label", lambda *a, **k: label)
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "hello, kaun?", "kal shaam ko", "haan", lang="hinglish")
    assert "Dellivery" in replies[0][0] and [w["action"] for w in writes] == ["reattempt"]


def test_an_unsure_hand_off_carries_on(monkeypatch):
    monkeypatch.setattr(ai, "label", lambda *a, **k: "wants_person")
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "blah zzz", "haan", "kal shaam ko", "haan")
    assert replies[1] == []                                  # a bare yes answers nothing: still with the person
    assert replies[2] and [w["action"] for w in writes] == ["reattempt"]


@pytest.mark.parametrize("text", ["the parcel came damaged", "delivery boy asked for extra 100 rupees", "my father passed away"])
def test_a_real_problem_stays_with_the_person(monkeypatch, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", text, "kal shaam ko", "haan")
    assert replies[1] == [] and replies[2] == [] and conv["state"] == "human" and not writes


def test_once_a_person_holds_it_the_agent_stays_out(monkeypatch):
    monkeypatch.setattr(ai, "label", lambda *a, **k: "wants_person")
    _, conv, _ = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "blah zzz")
    assert conv["plan"]["soft"] and agent.without_soft(conv["plan"]) is None


def test_our_own_words_are_never_masked_as_a_name():
    ours = "I am passing this to a person from our team."
    assert privacy.mask_text(ours) == ours
    assert privacy.mask_text("I am not at home") == "I am not at home"
    assert "Rahul" not in privacy.mask_text("I am Rahul Sharma") and "Rahul" not in privacy.mask_text("my name is Rahul")


def test_the_sample_desk_is_played_again_each_day(monkeypatch):
    day = datetime(2026, 12, 28, 10, 0, tzinfo=dates.IST)
    monkeypatch.setattr(dates, "now_ist", lambda: day)
    store = Store(":memory:")
    store.run("INSERT INTO ndrs(tenant, ndr_id, awb, source, status, first_seen, last_seen)"
              " VALUES('live','N1','LIVE1','poll','open',?,?)", (day.isoformat(), day.isoformat()))
    assert sample_desk.ensure(store)
    monkeypatch.setattr(dates, "now_ist", lambda: datetime.now(dates.IST))
    assert not sample_desk.refresh(store)                                  # same day: nothing to do
    store.change("UPDATE ndrs SET first_seen='2026-12-20T10:00:00+00:00' WHERE source='sample'")
    assert sample_desk.refresh(store)
    assert store.rows("SELECT COUNT(*) n FROM ndrs WHERE source='sample'")[0]["n"] == len(sample_desk.SAMPLES)
    assert store.rows("SELECT COUNT(*) n FROM conversations")[0]["n"] == len(sample_desk.SAMPLES)
    assert store.rows("SELECT COUNT(*) n FROM ndrs WHERE awb='LIVE1'")[0]["n"] == 1        # only samples were touched


def test_samples_never_use_the_ai(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    assert ai.label(Store(":memory:"), {"channel": "sample", "id": "x"}, "kya scene hai", post=lambda p: ("abuse", (1, 1))) is None


def test_no_repeated_word_can_hang_the_reader():
    """A pattern that backtracks can freeze the server on one odd message ("hi!!!! hi!!!! ..." did, before a fix)."""
    import time

    from app.understand import read
    for word in ("hi", "hello", "kaun", "no", "nahi", "kal", "near", "stop", "yes", "otp", "नहीं", "कल", "நாளை", "flat 7", "call me before"):
        for sep in (" ", ", ", "!!!! "):
            started = time.monotonic()
            read(((word + sep) * 300)[:1000] + "x", NOW)
            assert time.monotonic() - started < 2, (word, sep)


# Round 67, BA1: a complaint said after a soft handoff must reach a person, even if a day follows.
SOFT = {"en": "I want to talk to a person", "hinglish": "insaan se baat karao", "hi": "किसी इंसान से बात करवाओ",
        "ta": "ஒருத்தர் கிட்ட பேசணும்"}
SERIOUS = ["box was open and items missing", "rider asked 500 extra", "rider abused me", "my father passed away",
           "the parcel is damaged", "I'll sue you for this", "rider ne OTP manga"]


@pytest.mark.parametrize("lang", list(SOFT))
@pytest.mark.parametrize("text", SERIOUS)
def test_a_complaint_after_a_soft_handoff_stays_with_the_desk(monkeypatch, lang, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", SOFT[lang], text, "tomorrow evening", "yes",
                                 lang=lang)
    assert conv["state"] == "human" and not writes, (lang, text, replies)
    assert not (conv["plan"] or {}).get("soft")


@pytest.mark.parametrize("text", ["box was open and items missing, come tomorrow evening",
                                  "parcel is damaged, kal shaam ko bhejo"])
def test_a_complaint_with_a_day_in_the_same_message_stays_with_the_desk(monkeypatch, text):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "insaan se baat karao", text, "haan",
                                 lang="hinglish")
    assert conv["state"] == "human" and not writes


def test_small_talk_after_a_soft_handoff_still_lets_a_day_carry_on(monkeypatch):
    replies, conv, writes = chat(monkeypatch, "CUSTOMER_NOT_REACHABLE", "insaan se baat karao", "hello?", "ok",
                                 "kal shaam ko", "haan", lang="hinglish")
    assert [w["action"] for w in writes] == ["reattempt"]
