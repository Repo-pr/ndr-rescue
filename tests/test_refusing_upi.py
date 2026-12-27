"""Tester sets on 7589f48: "nahi chahiye" about something else, and refusing UPI in other words."""
import pytest
from datetime import datetime
from app import understand
from app.dates import IST

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)


@pytest.mark.parametrize("text", ["mujhe jhagda nahi chahiye", "kuch aur nahi chahiye, bas parcel de do",
                                  "mujhe koi bahana nahi chahiye", "मुझे झगड़ा नहीं चाहिए", "और कुछ नहीं चाहिए, बस पार्सल दे दो"])
def test_not_wanting_something_else_is_not_a_return(text):
    assert not understand.read(text, NOW).get("return"), text


@pytest.mark.parametrize("text", ["nahi chahiye", "mujhe nahi chahiye", "parcel nahi chahiye", "mujhe ye parcel nahi chahiye",
                                  "ab nahi chahiye bhaiya", "नहीं चाहिए", "मुझे यह पार्सल नहीं चाहिए", "अब नहीं चाहिए"])
def test_not_wanting_the_parcel_is_still_a_return(text):
    assert understand.read(text, NOW).get("return"), text


@pytest.mark.parametrize("text", ["I do not want to use UPI", "I don't want to pay by card", "dont want to pay via gpay"])
def test_refusing_upi_in_other_words_is_not_prepaid(text):
    assert not understand.read(text, NOW).get("prepaid"), text


@pytest.mark.parametrize("text", ["I want to pay online", "upi se pay karunga", "send the payment link"])
def test_asking_to_pay_online_still_works(text):
    assert understand.read(text, NOW).get("prepaid"), text


@pytest.mark.parametrize("text", ["mujhe jhagda nahi chahiye", "kuch aur nahi chahiye, bas parcel de do", "मुझे झगड़ा नहीं चाहिए"])
def test_a_no_about_something_else_does_not_start_a_return(store, tms, fake, text):
    from tests.test_after_booking import begin, send
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    reply = send(store, tms, c, text)
    row = store.rows("SELECT plan, state FROM conversations WHERE id=?", (c,))[0]
    assert '"rto"' not in (row["plan"] or ""), (text, reply)


@pytest.mark.parametrize("text", ["no", "nahi ji", "no thanks", "not interested", "இல்லை", "नहीं"])
def test_a_plain_no_to_the_refused_opening_still_asks_to_confirm_a_return(store, tms, fake, text):
    from tests.test_after_booking import begin, send
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, text)
    row = store.rows("SELECT plan, state FROM conversations WHERE id=?", (c,))[0]
    assert '"rto"' in (row["plan"] or "") and row["state"] == "confirm", text


@pytest.mark.parametrize("text", ["I don't need this anymore", "no longer required", "nahi lunga", "ab zarurat nahi hai",
                                  "Not needed anymore", "mann badal gaya, nahi lena"])
def test_not_needing_the_parcel_still_asks_to_confirm_a_return(store, tms, fake, text):
    from tests.test_after_booking import begin, send
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, text)
    row = store.rows("SELECT plan, state FROM conversations WHERE id=?", (c,))[0]
    assert '"rto"' in (row["plan"] or ""), text
