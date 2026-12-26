"""Round 51 NN1: an address typed one piece per message keeps every piece, in the order typed."""
import pytest
from app import agent
from tests.test_round13_14 import begin, send


def saved(fake):
    return fake.ships["AWB0001"].get("address") or {}


@pytest.mark.parametrize("pieces, line", [
    (["flat 12", "Rose Apartments", "near city mall", "560038"], "flat 12, Rose Apartments"),
    (["Rose Apartments", "flat 12", "near city mall", "560038"], "Rose Apartments, flat 12"),
    (["flat 12", "near city mall", "560038", "Rose Apartments"], "flat 12, Rose Apartments"),
    (["B-204", "Sunrise Towers", "Linking Road", "near HDFC bank", "400012"], "B-204, Sunrise Towers, Linking Road"),
    (["flat 12", "Shyam Nagar", "near city mall", "560038"], "flat 12, Shyam Nagar"),
    (["flat 12", "Sunday Bazaar Road", "near city mall", "560038"], "flat 12, Sunday Bazaar Road"),
    (["मकान 12", "शिव कॉलोनी", "मंदिर के पास", "110016"], "मकान 12, शिव कॉलोनी"),
])
def test_every_piece_is_kept(store, tms, fake, pieces, line):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in pieces:
        send(store, tms, c, p)
    reply = send(store, tms, c, "yes")
    assert saved(fake).get("line1") == line, (pieces, reply, saved(fake))


@pytest.mark.parametrize("noise", ["wait", "why?", "one sec", "ok"])
def test_noise_in_the_middle_is_not_a_piece(store, tms, fake, noise):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in ["flat 12", noise, "Rose Apartments", "near city mall", "560038"]:
        send(store, tms, c, p)
    send(store, tms, c, "yes")
    assert saved(fake).get("line1") == "flat 12, Rose Apartments", saved(fake)


def test_a_bare_house_number_asks_for_the_building(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    reply = send(store, tms, c, "12")
    assert "full address line" in reply[-1].en or "building" in reply[-1].en.lower(), reply


def test_a_place_piece_after_the_read_back_is_added_and_read_back_again(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in ["flat 12", "near city mall", "560038"]:
        send(store, tms, c, p)
    reply = send(store, tms, c, "Rose Apartments")
    assert "Rose Apartments" in reply[-1] and fake.writes_sent() == 0
    send(store, tms, c, "yes")
    assert saved(fake).get("line1") == "flat 12, Rose Apartments"


@pytest.mark.parametrize("text", ["tomorrow evening", "STOP", "4", "return it", "98" + "12345670"])
def test_these_are_never_address_pieces(store, tms, fake, text):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "flat 12")
    send(store, tms, c, text)
    from app import agent
    plan = agent.load(store, c)["plan"] or {}
    assert text.lower() not in str(plan.get("line1") or "").lower(), (text, plan)


# Round 54: shuffled pieces never replace the line; a place after a bare house number is the street.
@pytest.mark.parametrize("pieces, must", [
    (["H.No 88", "Shyam Nagar", "Gali 5", "near hanuman mandir", "110016"], ["h.no 88", "shyam nagar", "gali 5"]),
    (["110016", "H.No 88", "Shyam Nagar", "Gali 5", "near hanuman mandir"], ["h.no 88", "shyam nagar", "gali 5"]),
    (["Plot 4", "Evening Primrose Society", "sector 9", "behind school", "400021"], ["plot 4", "evening primrose society", "sector 9"]),
    (["near metro station", "Sunday Bazaar Road", "Green Meadows", "flat 301", "560038"],
     ["sunday bazaar road", "green meadows", "flat 301"]),
    (["Morning Star CHS", "C-12", "SV Road", "opp petrol pump", "400012"], ["morning star chs", "c-12", "sv road"]),
    (["door no 5", "ek min", "Krishna Villa", "near bus stand", "560038"], ["door no 5", "krishna villa"]),
])
def test_shuffled_pieces_are_all_kept(store, tms, fake, pieces, must):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in pieces:
        send(store, tms, c, p)
    send(store, tms, c, "yes")
    line = (saved(fake).get("line1") or "").lower()
    assert all(m in line for m in must) and "ek min" not in line, (pieces, saved(fake))


def test_a_correction_still_replaces(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in ["Flat 7, Lake Road", "near Metro Mall", "560038"]:
        send(store, tms, c, p)
    send(store, tms, c, "actually it is Flat 9, Hill Road")
    send(store, tms, c, "yes")
    assert "lake road" not in (saved(fake).get("line1") or "").lower()


# Round 55 (SS1 to SS4) and RR4.
@pytest.mark.parametrize("pieces, must, never", [
    (["110016", "22/7", "Netaji Nagar", "Block D", "near police station"], ["22/7", "netaji nagar", "block d"], []),
    (["110016", "khasra 14", "Chhota Bazaar", "ward no 6", "near water tank"], ["khasra 14", "chhota bazaar", "ward no 6"], []),
    (["Noon Plaza", "shop 4", "near bus depot", "400012"], ["noon plaza", "shop 4"], []),
    (["Flat 7", "Main Road", "near SBI", "560038"], ["flat 7", "main road"], []),
    (["Flat 7", "acha", "Lake Road", "near SBI", "560038"], ["flat 7", "lake road"], ["acha"]),
    (["Flat 7", "I don't know the pincode", "Lake Road", "near SBI", "560038"], ["flat 7", "lake road"], ["know"]),
    (["Flat 7", "theek hai", "Lake Road", "near SBI", "560038"], ["flat 7", "lake road"], ["theek"]),
])
def test_round55_pieces(store, tms, fake, pieces, must, never):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in pieces:
        send(store, tms, c, p)
    send(store, tms, c, "yes")
    line = (saved(fake).get("line1") or "").lower()
    assert all(m in line for m in must) and not any(n in line for n in never), (pieces, saved(fake))


def test_dont_know_the_pincode_asks_again(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, "Flat 7 near Metro Mall")
    reply = send(store, tms, c, "I don't know the pincode")
    assert "pincode" in getattr(reply[0], "en", str(reply[0])).lower()
    assert "know" not in (agent.load(store, c)["plan"].get("line1") or "")
