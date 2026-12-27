"""The open judge view never hands out a customer's private chat link, and masks every way a phone or an
address can be typed (round 68, BB1 and BB2)."""
from app import agent, privacy
from tests.test_open_judge import Web, guest, world   # noqa: F401  (pytest fixture)


def _token(app, conv_id):
    return agent.load(app.app.state.store, conv_id)["chat_token"]


def test_no_customer_link_for_a_live_chat(world):
    server, ids = world
    store = server.app.state.store
    token = agent.load(store, ids["poll"])["chat_token"]
    for web in (guest(server), _judge(server)):
        one = f"/api/console/conversations/{ids['poll']}"
        for path in (one, one + "/what-happened", "/api/console/ndrs?status=all", "/api/console/queue",
                     "/api/console/activity"):
            reply = web.get(path)
            assert token not in reply.text, path
        conv = web.get(one).json()["conversation"]
        assert "chat_token" not in conv and "phone_hash" not in conv and "tenant" not in conv
        assert conv["link_hidden"] is True


def test_demo_chats_keep_their_link_and_ops_keeps_every_link(world):
    server, ids = world
    store = server.app.state.store
    web = guest(server)
    demo = web.get(f"/api/console/conversations/{ids['demo']}").json()["conversation"]
    assert demo["chat_token"] == agent.load(store, ids["demo"])["chat_token"]
    ops = Web(server)
    assert ops.post("/api/console/login", json={"password": "right-password"}).status_code == 200
    live = ops.get(f"/api/console/conversations/{ids['poll']}").json()["conversation"]
    assert live["chat_token"] == agent.load(store, ids["poll"])["chat_token"]


def _judge(server):
    web = Web(server)
    assert web.post("/api/console/login", json={"password": "judge-password"}).status_code == 200
    return web


def test_phones_in_any_form_are_masked():
    for typed in ("98123 45678", "98123-45678", "+91 98123 45678", "९८१२३४५६७८", "௯௮௧௨௩௪௫௬௭௮", "98123" + "45678"):
        out = privacy.mask_text(f"call me on {typed} please")
        assert "98123" not in out and "९८१२३" not in out and "௯௮௧" not in out, (typed, out)
        assert out.endswith("5678 please"), out


def test_a_customer_message_with_an_address_is_hidden_whole():
    for text in ("i live at Flat 12B, Rose Apartments, Sector 9, near SBI ATM, 560038, come tomorrow evening",
                 "Wrong address. It is Flat 12, Rose Apartments, Sector 9, pincode 560038",
                 "H.No 88, Shyam Nagar, Gali 5, 302019"):
        assert privacy.mask_customer(text) == "[address]", text
    for text in ("tomorrow evening", "yes", "haan kal subah", "STOP"):
        assert privacy.mask_customer(text) == text, text


def test_names_and_phones_still_masked_in_other_customer_messages():
    out = privacy.mask_customer("mera naam Ravi Kumar hai, number 98123 45678")
    assert "Ravi" not in out and "Kumar" not in out and "98123" not in out


def test_names_in_any_case_and_our_read_back_of_an_address_are_masked():
    for text in ("this is meenakshi sharma", "mera naam Meenakshi Sharma hai", "I am Meenakshi Sharma"):
        out = privacy.mask_customer(text)
        assert "eenakshi" not in out and "harma" not in out, out
    parts = privacy.parts_from_messages(["i live at Flat 12B, Rose Villa, MG Road, come tomorrow evening"])
    ours = privacy.mask_text("To confirm, the new address is: Flat 12B, Rose Villa, MG Road.", parts, names=False)
    assert "Rose Villa" not in ours and "MG Road" not in ours, ours


def test_the_judge_view_masks_names_and_addresses_everywhere_in_a_chat(world):
    server, ids = world
    store = server.app.state.store
    tms = server.app.state.make_tms("")
    for text in ("this is meenakshi sharma", "i live at Flat 12B, Rose Villa, MG Road, come tomorrow evening"):
        agent.handle(store, tms, ids["poll"], text)
    one = f"/api/console/conversations/{ids['poll']}"
    for path in (one, one + "/what-happened"):
        body = guest(server).get(path).text.lower()
        for secret in ("meenakshi", "sharma", "rose villa", "mg road", "12345678"):
            assert secret not in body, (path, secret)
