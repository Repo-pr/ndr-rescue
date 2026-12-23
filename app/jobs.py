"""Work that runs at startup and then every minute, in one background thread.

1. flush(): finish pending TMS writes, for our key AND every tester's saved key.
2. follow_up(): tell customers when a pending write has finished.
3. nudge(): one reminder for customers who went quiet, then a person.
"""
import logging
import threading
import time

from app import agent, config, outbox

log = logging.getLogger("ndr.jobs")


def keys_with_pending(store):
    """Every TMS key that has a write waiting. Keys come from conversations,
    so a tester's write can still be finished after a restart."""
    keys = {r["tms_key"] for r in store.rows(
        "SELECT DISTINCT c.tms_key FROM conversations c JOIN outbox o"
        " ON o.tenant = c.tenant WHERE o.status = 'pending'")}
    if config.TMS_API_KEY:
        keys.add(config.TMS_API_KEY)
    return keys


def run_once(store, make_tms):
    for key in keys_with_pending(store):
        try:
            results = outbox.flush(store, make_tms(key))
            if results:
                log.info("flush: %d pending writes tried", len(results))
        except Exception:                           # one bad key must not stop the others
            log.exception("flush failed for one key")
    try:
        agent.follow_up(store, make_tms)
        agent.nudge(store, remind_after=config.REMIND_AFTER_MIN, handoff_after=config.HANDOFF_AFTER_MIN)
    except Exception:
        log.exception("follow-up or reminder job failed")


def start(store, make_tms, every=60):
    """Run once now (finishes writes left by a crash), then every minute."""
    def loop():
        while True:
            run_once(store, make_tms)
            time.sleep(every)
    thread = threading.Thread(target=loop, name="ndr-jobs", daemon=True)
    thread.start()
    return thread
