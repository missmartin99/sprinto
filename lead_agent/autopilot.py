"""Autonomous mode for Demo Day: read new replies, let the agent answer, send what it wrote, every few seconds.

The human gate stays where it matters: every FIRST email still needs a click. After that, replies from the one
evaluator/test address are answered without one. A message that breaks a rule (unverified number, competitor,
forbidden phrase) is held for a person, a blocked person is never written to, and nothing can reach a prospect,
because sender.py only ever addresses the test inbox or the evaluator inbox.
"""
import logging
import threading
import time
from datetime import datetime, timezone

from . import agent, config, db, inbox

log = logging.getLogger(__name__)
_lock = threading.Lock()
_thread: threading.Thread | None = None
INTERVAL = 4          # seconds between checks


def step(service=None) -> list[str]:
    """One pass: new replies in, answers out. Returns what happened."""
    if not agent.autopilot_on():
        return []
    done: list[str] = []
    if config.EMAIL_MODE in ("test", "evaluate"):
        done += inbox.sync(service)
    done += agent.auto_send_pending(service)
    db.set_meta("autopilot_last", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    db.set_meta("autopilot_error", "")
    return done


def _loop() -> None:
    while True:
        try:
            step()
        except Exception as e:                       # never die: a Gmail or model hiccup is retried next pass
            log.warning("autopilot pass failed: %s", e)
            try:
                db.set_meta("autopilot_error", str(e)[:200])
            except Exception:
                pass
        time.sleep(INTERVAL)


def ensure_running() -> None:
    """Start the background watcher once per process (safe to call on every page load)."""
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="autopilot", daemon=True)
            _thread.start()
