"""SQLite storage in one file, so data survives a restart.

WHY it matters: a write is saved here BEFORE it goes to the TMS. If the
server crashes, the saved row (with its Idempotency-Key) is still on disk.
"""
import sqlite3
import threading

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant     TEXT NOT NULL,      -- short hash of the TMS key, never the key itself
    awb        TEXT NOT NULL,      -- the shipment
    action     TEXT NOT NULL,      -- reattempt | address | prepaid | rto | opt_out
    payload    TEXT NOT NULL,      -- the JSON body we send (for an address, the address)
    idem_key   TEXT NOT NULL UNIQUE,
    status     TEXT NOT NULL,      -- pending | done | rejected | needs_human
    attempts   INTEGER NOT NULL DEFAULT 0,
    error      TEXT,               -- the TMS error code, or our own reason
    response   TEXT,               -- the parts of the TMS reply we need, as JSON
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- Second safety net: the database itself refuses a second live re-attempt,
-- prepaid switch, return or opt-out for one shipment. A rejected row may be
-- followed by a new one. Addresses are left out: a corrected address is allowed.
-- A person's correction of a wrong reschedule marks the old row 'superseded',
-- so it no longer counts as the one live booking.
DROP INDEX IF EXISTS one_live_write;
CREATE UNIQUE INDEX IF NOT EXISTS one_live_write_v2
    ON outbox(tenant, awb, action) WHERE status NOT IN ('rejected', 'superseded') AND action != 'address';
CREATE TABLE IF NOT EXISTS conversations (
    id         TEXT PRIMARY KEY,   -- random, so nobody can guess another chat
    tenant     TEXT NOT NULL,      -- short hash of the TMS key
    tms_key    TEXT NOT NULL,      -- kept so a restart can finish a write. NEVER logged or shown.
    awb        TEXT NOT NULL,
    ndr_id     TEXT,
    brand      TEXT,
    reason     TEXT,               -- the failure reason from the TMS
    first_name TEXT,
    city       TEXT,
    cod_amount INTEGER,
    lang       TEXT NOT NULL,      -- en | hinglish | hi | ta: the language we reply in
    state      TEXT NOT NULL,      -- open | confirm | processing | done | closed | human | opted_out
    plan       TEXT,               -- JSON: what we are about to write, waiting for YES
    unclear    INTEGER NOT NULL DEFAULT 0,
    reminders  INTEGER NOT NULL DEFAULT 0,
    channel    TEXT NOT NULL DEFAULT 'eval',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_agent_at TEXT,
    last_customer_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    sender          TEXT NOT NULL, -- customer | agent | person
    text            TEXT NOT NULL,
    note            TEXT,          -- for agent messages: which rule fired and why
    created_at      TEXT NOT NULL,
    text_en         TEXT,          -- our reply's exact English (fixed templates), when not English already
    understood      TEXT           -- for a customer message: what the rules understood, in English
);
-- STOP is forever: checked before every message, even in a new conversation.
CREATE TABLE IF NOT EXISTS opt_outs (
    tenant     TEXT NOT NULL,
    awb        TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (tenant, awb)
);
-- Every NDR we have seen, from polling or the webhook. One row per NDR, so
-- seeing it twice (pages shift, the webhook repeats) never starts two chats.
-- No phone number or address is kept here: the TMS has those.
CREATE TABLE IF NOT EXISTS ndrs (
    tenant          TEXT NOT NULL,
    ndr_id          TEXT NOT NULL,
    awb             TEXT NOT NULL,
    brand           TEXT,
    reason          TEXT,
    cod_amount      INTEGER,
    payment_mode    TEXT,
    city            TEXT,
    lang            TEXT,
    attempt_no      INTEGER,
    attempted_at    TEXT,
    status          TEXT NOT NULL DEFAULT 'open',
    source          TEXT NOT NULL,              -- poll | webhook | eval
    conversation_id TEXT,                       -- set once, when we contact the customer
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL,
    PRIMARY KEY (tenant, ndr_id)
);
-- The shipment timeline: everything we did and why, besides chat messages.
-- Attempt check: "needs checking" flags. Never blocks a rescue.
CREATE TABLE IF NOT EXISTS attempt_flags (
    tenant  TEXT NOT NULL,
    awb     TEXT NOT NULL,
    why     TEXT NOT NULL,          -- disputed | night
    at      TEXT NOT NULL,
    PRIMARY KEY (tenant, awb, why)
);
-- Small settings for the whole app, like the desk's pause switch (app/pause.py).
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY,
    tenant  TEXT NOT NULL,
    awb     TEXT NOT NULL,
    at      TEXT NOT NULL,
    kind    TEXT NOT NULL,          -- ndr_found, write_saved, write_sent, write_result ...
    detail  TEXT                    -- JSON, never a phone number or address
);
CREATE INDEX IF NOT EXISTS events_by_awb ON events(tenant, awb, at);
-- Per-brand settings, edited in the console. A brand with no row gets the defaults.
CREATE TABLE IF NOT EXISTS brands (
    name      TEXT PRIMARY KEY,
    tone      TEXT NOT NULL DEFAULT 'friendly',             -- friendly | formal
    actions   TEXT NOT NULL DEFAULT '["reattempt","address","prepaid","rto"]',
    languages TEXT NOT NULL DEFAULT '["en","hinglish","hi","ta"]'
);
-- Every call to the AI model, for the cost per rescue. Never the message text.
CREATE TABLE IF NOT EXISTS ai_calls (
    id            INTEGER PRIMARY KEY,
    at            TEXT NOT NULL,
    conversation_id TEXT,
    label         TEXT,             -- what it answered, or timeout / error
    input_tokens  INTEGER,
    output_tokens INTEGER,
    ms            INTEGER
);
-- For addresses: only one may be on its way at a time, so an older one can
-- never arrive after a newer one.
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_address
    ON outbox(tenant, awb) WHERE action = 'address' AND status = 'pending';
"""


class Store:
    def __init__(self, path):
        # isolation_level=None: every statement is saved at once (autocommit).
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()        # one statement at a time across threads
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        for table, column in (("conversations", "chat_token TEXT"), ("brands", "remind_after_min INTEGER"),
                              ("messages", "text_en TEXT"), ("messages", "understood TEXT"),
                              ("ai_calls", "channel TEXT"), ("opt_outs", "phone_hash TEXT"),
                              ("conversations", "phone_hash TEXT")):
            try:                                      # an older database lacks the new column
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
            except sqlite3.OperationalError:
                pass                                  # already there
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS chat_by_token ON conversations(chat_token)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS opt_out_by_person ON opt_outs(tenant, phone_hash)")

    def rows(self, sql, args=()):
        """Run a SELECT and return a list of dicts."""
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def run(self, sql, args=()):
        """Run an INSERT and return the new row id."""
        with self.lock:
            return self.conn.execute(sql, args).lastrowid

    def change(self, sql, args=()):
        """Run an UPDATE and return how many rows it changed."""
        with self.lock:
            return self.conn.execute(sql, args).rowcount
