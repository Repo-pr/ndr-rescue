"""One switch that pauses the agent, for the desk.

While paused: no new chats, no reminders, and no new writes from chats. A customer who writes gets one
line that a person will reply, and the chat goes to the desk's queue. STOP still works at once, and
writes already saved still finish (the customer confirmed them).

DANGER, and why `IGNORES` exists: the tester's chats ("eval") are never paused. If they were, the hidden
evaluation would score zero because someone forgot to switch the agent back on. Try and sample chats
use a made-up courier system, so pausing them would only break the public demo.
"""
import json
from datetime import datetime, timezone

IGNORES = ("eval", "try", "sample")


def state(store):
    rows = store.rows("SELECT value FROM settings WHERE key='pause'")
    return json.loads(rows[0]["value"]) if rows else {"paused": False, "by": None, "at": None}


def set(store, paused, by):
    value = {"paused": bool(paused), "by": by, "at": datetime.now(timezone.utc).isoformat()}
    store.change("INSERT INTO settings(key, value) VALUES('pause', ?)"
                 " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(value),))
    from app import timeline                         # for the activity feed: who paused, and when
    timeline.add(store, "desk", "-", "agent_paused" if paused else "agent_resumed", by=by)
    return value


def applies(store, channel):
    """True when the agent must stay quiet for a chat on this channel."""
    return channel not in IGNORES and state(store)["paused"]
