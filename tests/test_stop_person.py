"""Plan item A / round 40 DD1: STOP means the person, not one parcel. Eval, try, demo and sample chats stay out."""
from datetime import timedelta
import pytest
from app import agent, dates
from app.db import Store


def chat(store, tms, fake, awb, phone, channel="chat"):
    fake.ndrs[awb]["customer"]["phone"] = phone
    return agent.start(store, tms, tms.ndr(awb), channel=channel)


@pytest.mark.parametrize("p1, p2", [("98" + "12345670", "98" + "12345670"), ("+91 98" + "12345670", "098" + "12345670"),
                                    ("98123 45670", "+91-98" + "12345670")])
def test_stop_on_one_parcel_silences_the_persons_next_parcel(store, tms, fake, p1, p2):
    c1, _ = chat(store, tms, fake, "AWB0001", p1)
    agent.handle(store, tms, c1, "STOP")
    c2, first = chat(store, tms, fake, "AWB0002", p2)
    assert first == []
    assert agent.load(store, c2)["state"] == "human"


def test_another_persons_parcel_is_still_messaged(store, tms, fake):
    c1, _ = chat(store, tms, fake, "AWB0001", "98" + "12345670")
    agent.handle(store, tms, c1, "STOP")
    _, first = chat(store, tms, fake, "AWB0002", "97" + "12345671")
    assert first


def test_no_phone_is_never_matched(store, tms, fake):
    c1, _ = chat(store, tms, fake, "AWB0001", "")
    agent.handle(store, tms, c1, "STOP")
    _, first = chat(store, tms, fake, "AWB0002", "")
    assert first


@pytest.mark.parametrize("channel", ["eval", "try", "demo", "sample"])
def test_tester_and_demo_chats_are_left_out(store, tms, fake, channel):
    c1, _ = chat(store, tms, fake, "AWB0001", "98" + "12345670", channel=channel)
    agent.handle(store, tms, c1, "STOP")
    _, first = chat(store, tms, fake, "AWB0002", "98" + "12345670", channel=channel)
    assert first


def test_stop_between_the_first_message_and_the_reminder(store, tms, fake):
    c1, _ = chat(store, tms, fake, "AWB0001", "98" + "12345670")
    c2, _ = chat(store, tms, fake, "AWB0002", "98" + "12345670")
    agent.handle(store, tms, c1, "STOP")
    later = dates.now_ist().replace(hour=12) + timedelta(days=0)
    store.change("UPDATE conversations SET last_agent_at=? WHERE id=?",
                 ((later - timedelta(hours=5)).astimezone(dates.timezone.utc).isoformat(), c2))
    agent.nudge(store, now=later, remind_after=60)
    rows = store.rows("SELECT sender, text FROM messages WHERE conversation_id=?", (c2,))
    assert agent.load(store, c2)["state"] == "human"
    assert not any("reminder" in (r["text"] or "").lower() for r in rows if r["sender"] == "agent")
    assert sum(1 for r in rows if r["sender"] == "agent") == 1        # only the first message


def test_no_phone_number_is_stored(store, tms, fake):
    c1, _ = chat(store, tms, fake, "AWB0001", "98" + "12345670")
    agent.handle(store, tms, c1, "STOP")
    dump = "\n".join(store.conn.iterdump())
    assert "12345670" not in dump


def test_an_old_database_gets_the_new_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE opt_outs (tenant TEXT NOT NULL, awb TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (tenant, awb))")
    con.execute("INSERT INTO opt_outs VALUES ('t', 'A1', 'x')")
    con.commit(); con.close()
    store = Store(str(path))
    assert store.rows("SELECT phone_hash FROM opt_outs")[0]["phone_hash"] is None
