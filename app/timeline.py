"""The shipment timeline: every message, decision, write, retry and result.

Chat messages already carry the rule that fired (messages.note). Everything
else (an NDR found, a write saved, each send and its tries, the result) goes
in the events table through add(). show() merges both, oldest first.
"""
import json
from datetime import datetime, timezone


def add(store, tenant, awb, kind, **detail):
    store.run("INSERT INTO events(tenant, awb, at, kind, detail) VALUES(?,?,?,?,?)",
              (tenant, awb, datetime.now(timezone.utc).isoformat(), kind, json.dumps(detail)))


def show(store, tenant, awb):
    """Everything about one shipment, oldest first."""
    items = [{"at": e["at"], "kind": e["kind"], **json.loads(e["detail"] or "{}")}
             for e in store.rows("SELECT * FROM events WHERE tenant=? AND awb=? ORDER BY id", (tenant, awb))]
    for m in store.rows(
            "SELECT m.created_at, m.sender, m.text, m.note FROM messages m JOIN conversations c"
            " ON c.id = m.conversation_id WHERE c.tenant=? AND c.awb=? ORDER BY m.id", (tenant, awb)):
        items.append({"at": m["created_at"], "kind": f"message_{m['sender']}", "text": m["text"],
                      "why": m["note"]})
    return sorted(items, key=lambda i: i["at"])
