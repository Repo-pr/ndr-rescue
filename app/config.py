"""Settings, read from environment variables.

WHY env vars: keys and passwords must never be written in the code or repo.
On the server they live in a .env file that git ignores.
"""
import os

TMS_BASE_URL = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
TMS_API_KEY = os.environ.get("TMS_API_KEY", "")          # our own sandbox key
DB_PATH = os.environ.get("DB_PATH", "ndr.db")
ENABLE_EVAL_HOOKS = os.environ.get("ENABLE_EVAL_HOOKS", "0") == "1"
RUN_JOBS = os.environ.get("RUN_JOBS", "1") == "1"         # tests switch the background job off
REMIND_AFTER_MIN = int(os.environ.get("REMIND_AFTER_MIN", "60"))    # question for Ritu
HANDOFF_AFTER_MIN = int(os.environ.get("HANDOFF_AFTER_MIN", "120"))

# Intake: how often to walk the open-NDR list, and how many new customers to
# contact per minute (failed twice first, then the most rupees at risk).
POLL_EVERY_MIN = int(os.environ.get("POLL_EVERY_MIN", "5"))
CONTACT_PER_RUN = int(os.environ.get("CONTACT_PER_RUN", "20"))
# The webhook URL ends with this secret, so strangers can't call it.
WEBHOOK_TOKEN = os.environ.get("WEBHOOK_TOKEN", "")

# Ops console login. If ADMIN_PASSWORD is empty, nobody can log in.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
# A second login for judges: they can look and try demo chats, not change settings.
JUDGE_PASSWORD = os.environ.get("JUDGE_PASSWORD", "")
# "Open as a judge" with no password: what a judge sees, always masked. OPEN_JUDGE=0 switches it off.
OPEN_JUDGE = os.environ.get("OPEN_JUDGE", "1") == "1"
# The organisers' test chats join that view when submissions close (28 Dec, 00:00 IST), so judges find their
# own tests there and no other contestant can read them while it still matters.
TESTER_CHATS_OPEN_FROM = os.environ.get("TESTER_CHATS_OPEN_FROM", "2026-12-28T00:00:00+05:30")
# Signs the login cookie. Empty means a new random one each start (everyone logs in again).
SESSION_SECRET = os.environ.get("SESSION_SECRET", "")

# The free AI model, used only when the rules understand nothing. Empty key = off.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
# At most this many AI model calls in any 24 hours, for the whole server. Past it the rules answer alone,
# so a busy public demo can never run up a bill. 400 NDRs a day call it for about 1 message in 20.
AI_CALLS_PER_DAY = int(os.environ.get("AI_CALLS_PER_DAY", "500"))
AI_CALLS_PER_DAY_PUBLIC = int(os.environ.get("AI_CALLS_PER_DAY_PUBLIC", "200"))   # try and demo chats, apart
# Where customers open their chat: https://<PUBLIC_URL>/c/<token>
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
