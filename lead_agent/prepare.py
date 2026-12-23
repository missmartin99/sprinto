"""One-click demo preparation that runs in the background, so a slow pass never freezes the page or drops the connection."""
import logging
import threading
import time

from . import db, emailer, pipeline

log = logging.getLogger(__name__)
STALE = 20 * 60        # a "running" job older than this died with a restart


def status() -> dict:
    state = db.get_meta("prepare_state", "idle")
    since = float(db.get_meta("prepare_since", "0") or 0)
    if state == "running" and time.time() - since > STALE:
        state = "idle"
    return {"state": state, "step": db.get_meta("prepare_step"), "since": since, "error": db.get_meta("prepare_error"),
            "seconds": round(time.time() - since) if state == "running" else None}


def _job(draft: bool) -> None:
    try:
        db.set_meta("prepare_step", "Finding and screening companies")
        pipeline.run_daily()
        if draft:
            db.set_meta("prepare_step", "Writing the emails")
            emailer.draft_all()
        db.set_meta("prepare_state", "done")
        db.set_meta("prepare_step", "Ready: review and send")
    except Exception as e:
        log.exception("prepare failed")
        db.set_meta("prepare_state", "error")
        db.set_meta("prepare_error", str(e)[:200])


def start(draft: bool = True, fresh: bool = True) -> bool:
    """False if a job is already running. fresh=True begins a new demo run: the Live page then shows only what this run creates."""
    if status()["state"] == "running":
        return False
    if fresh:
        db.new_session()
    db.set_meta("prepare_state", "running")
    db.set_meta("prepare_since", str(time.time()))
    db.set_meta("prepare_error", "")
    threading.Thread(target=_job, args=(draft,), daemon=True, name="prepare").start()
    return True
