"""Shared test setup: a fake clock, a fake TMS, a client and a fresh database."""
import os

# Before any app module reads its settings: no database file, no background job.
os.environ.setdefault("DB_PATH", ":memory:")
os.environ.setdefault("RUN_JOBS", "0")
os.environ.setdefault("ENABLE_EVAL_HOOKS", "1")

from datetime import datetime

import pytest

from app import dates
from app.db import Store
from app.tms import TMS, RateLimiter
from tests.fake_tms import FakeClock, FakeTMS

# Pretend it is Wednesday 23 Dec 2026, 10:00 AM in India, in every test.
FIXED_NOW = datetime(2026, 12, 23, 10, 0, tzinfo=dates.IST)


@pytest.fixture(autouse=True)
def fixed_time(monkeypatch):
    monkeypatch.setattr(dates, "now_ist", lambda: FIXED_NOW)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def fake(clock):
    return FakeTMS(clock)


def make_client(fake, clock, max_tries=6):
    limiter = RateLimiter(clock=clock.now, sleep=clock.sleep)
    tms = TMS("https://tms.test", fake.key, transport=fake, sleep=clock.sleep,
              limiter=limiter, max_tries=max_tries)
    tms.clock = clock.now           # the client measures its time limits on the fake clock
    return tms


@pytest.fixture
def tms(fake, clock):
    return make_client(fake, clock)


@pytest.fixture
def store():
    return Store(":memory:")
