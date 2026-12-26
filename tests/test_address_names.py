"""Tester rounds 32 and 33: building and area names that look like days or times must survive.

The rule: every word of the address the customer typed is in what we save, apart from a fixed list
(joining words, day and time words standing on their own, "please", "bhej do" and the like). A missing
building name is a failed delivery; an extra "evening" is harmless."""
import re

import pytest

from app import understand

FILLER = r"^(near|landmark|opposite|opp|behind|above|ke|paas|pass|saamne|samne|peeche|upar|के|पास|सामने|पीछे|அருகில்|எதிரில்|pincode|pin|is)$"


def saved_words(a):
    return " ".join(str(a.get(k) or "") for k in ("line1", "landmark", "pincode", "city")).lower()


@pytest.mark.parametrize("text,must", [
    ("Morning Glory Apartments, Flat 3, near SBI Bank, 560038", ["morning", "glory", "flat"]),
    ("Evening Star Society B-4, opposite SBI Bank, 560038", ["evening", "star", "b-4"]),
    ("Shaam Nagar, ghar 17, near Hanuman mandir, 302012", ["shaam", "nagar", "17"]),
    ("Friday Market, shop 11, near bus stand, 110024", ["friday", "market", "11"]),
    ("Kal Bhairav Mandir road, house 9, near post office, 221001", ["kal", "bhairav", "9"]),
    ("Today Heights, Flat 1102, near DMart, 400703", ["today", "heights", "1102"]),
    ("Night Queen Apartments, 2B, near metro, 560038", ["night", "queen", "2b"]),
    ("Evening Breeze Residency, Flat 5, near Big Bazaar, 500032", ["evening", "breeze", "5"]),
    ("Morning Star Villa 12, near church, 682001", ["morning", "star", "12"]),
    ("फ्लैट 302, सुबह अपार्टमेंट, स्कूल के सामने, 560038", ["फ्लैट", "302", "सुबह", "अपार्टमेंट"]),
    ("45, காலை மலர் குடியிருப்பு, பள்ளி எதிரில், 600017", ["45", "காலை", "மலர்"]),
    ("Flat 3, Sunday Market Road, near SBI, 560038", ["sunday", "market"]),
])
def test_names_that_look_like_days_or_times_are_kept(text, must):
    a = understand.read_address(text)
    got = saved_words(a)
    for w in must:
        assert w in got, (w, a)


@pytest.mark.parametrize("text,line1", [
    ("tomorrow evening, Flat 7, Lake Road, near Metro Mall, 560038", "Flat 7, Lake Road"),
    ("Tomorrow evening at Flat 7, Lake Road, near Metro Mall 560038 not the old one", "Flat 7, Lake Road"),
    ("Friday morning 12 Nehru Street, near SBI, 560038", "12 Nehru Street"),
    ("kal shaam 12 Nehru Street, SBI bank ke paas, 560038 par bhejo", "12 Nehru Street"),
    ("Flat 7, Lake Road, near Metro Mall, 560038, please", "Flat 7, Lake Road"),
    ("ko Flat 7, Lake Road, near Metro Mall, 560038", "Flat 7, Lake Road"),
    ("Flat 7, Lake Road, near Metro Mall, 560038. Call before coming", "Flat 7, Lake Road"),
])
def test_when_and_extras_are_not_saved_in_the_line(text, line1):
    assert understand.read_address(text)["line1"] == line1


@pytest.mark.parametrize("text", ["Flat 7, Lake Road, above Cafe Coffee Day, 560038",
                                  "Flat 7, Lake Road, park ke peeche, 560038"])
def test_above_and_behind_are_landmarks(text):
    a = understand.read_address(text)
    assert a["landmark"], a


ADDRESSES = [
    "Morning Glory Apartments, Flat 3, near SBI Bank, 560038", "Shaam Nagar, ghar 17, near Hanuman mandir, 302012",
    "H.No. 14/2, Gandhi Gali, opposite Ram Mandir, 226001", "#77 1st Main 3rd Cross, near Corner House, 560034",
    "C/O Ramesh, Plot 9, Sector 21, near Sunday Bazaar, 122001", "Tower B 1203, Prestige Lakeside, near Varthur Lake, 560087",
    "फ्लैट 302, सुबह अपार्टमेंट, स्कूल के सामने, 560038", "45, காலை மலர் குடியிருப்பு, பள்ளி எதிரில், 600017",
    "Return Gate Society, B-12, near Yes Bank building, 400076", "Kal Bhairav Mandir road, house 9, near post office, 221001",
]


@pytest.mark.parametrize("text", ADDRESSES)
def test_every_word_the_customer_typed_is_kept(text):
    a = understand.read_address(text)
    got = saved_words(a)
    for w in re.findall(r"[^\s,]+", text.lower()):
        if re.match(FILLER, w):
            continue
        assert w in got, (w, a)


@pytest.mark.parametrize("text", ["Flat 7, Lake Road, near Metro Mall, 560038, thanks",
                                  "Flat 7, Lake Road, near Metro Mall, 560038 jaldi bhejo",
                                  "Flat 7, Lake Road, near Metro Mall, 560038, thank you"])
def test_thanks_and_hurry_after_the_pincode_are_not_saved(text):
    a = understand.read_address(text)
    assert a["pincode"] == "560038"
    got = saved_words(a)
    assert "thank" not in got and "jaldi" not in got and "thanks" not in got
