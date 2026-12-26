"""Round 51 NN1: an address typed one piece per message keeps every piece, in the order typed."""
import pytest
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
