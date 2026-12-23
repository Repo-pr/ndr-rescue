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
