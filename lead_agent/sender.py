"""SEND: only verified, approved drafts leave, and only to an isolated test inbox.

There is deliberately NO code path that addresses a prospect. Whatever the draft's intended recipient is, the message
goes to config.TEST_INBOX_EMAIL (EMAIL_MODE=test, via Gmail with OAuth) or is written to outbox/ as an .eml file
(EMAIL_MODE=simulate, the default). The intended recipient is recorded in the subject, a header and a banner.
Outward cold outreach uses Gmail OAuth from the growth lead's own mailbox (1-to-1, one-time approval, no password);
transactional email APIs (Resend, SendGrid) are not used for it because their terms ban unsolicited outbound.
"""
import base64
import logging
import re
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from . import config, db

log = logging.getLogger(__name__)
TOKEN_FILE = "gmail_token.json"
OUTBOX = Path("outbox")


def build_message(draft: dict, to_addr: str) -> EmailMessage:
    """The message that is actually sent: addressed to `to_addr` (the test inbox), never to the prospect."""
    intended = f"{draft['to_name']} <{draft['to_email'] or 'no email yet'}>, {draft['to_role']}"
    msg = EmailMessage()
    msg["To"] = to_addr
    msg["Subject"] = f"[TEST for {draft['to_name']}] {draft['final_subject'] or draft['subject']}"
    msg["X-Intended-Recipient"] = intended
    msg.set_content(f"--- TEST ONLY. Intended recipient: {intended} ---\n\n{draft['final_body'] or draft['body']}")
    return msg


def _gmail_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    if not Path(TOKEN_FILE).exists():
        raise RuntimeError(f"{TOKEN_FILE} not found. Run:  python -m lead_agent.gmail_auth  (needs credentials.json)")
    creds = Credentials.from_authorized_user_file(TOKEN_FILE, ["https://www.googleapis.com/auth/gmail.send"])
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_draft(draft_id: int, service=None) -> dict:
    """Send one APPROVED/EDITED draft to the test inbox (or simulate). Never touches a prospect's address."""
    with db.connect() as c:
        d = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if d is None:
            raise KeyError(f"draft {draft_id} not found")
        d = dict(d)
    if d["status"] not in ("approved", "edited"):
        raise ValueError(f"draft {draft_id} is {d['status']}: only approved drafts are sent")
    if d["send_status"] in ("sent", "simulated"):
        return {"send_status": d["send_status"], "note": "already sent"}
    mode, err, sent_to = config.EMAIL_MODE, None, None
    try:
        if mode == "test":
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", config.TEST_INBOX_EMAIL or ""):
                raise RuntimeError("TEST_INBOX_EMAIL is not set to a valid address")
            sent_to = config.TEST_INBOX_EMAIL
            msg = build_message(d, sent_to)
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
            (service or _gmail_service()).users().messages().send(userId="me", body={"raw": raw}).execute()
            status = "sent"
        else:                                   # simulate: write the exact message that would be sent
            mode = "simulate"
            OUTBOX.mkdir(exist_ok=True)
            sent_to = config.TEST_INBOX_EMAIL or "(simulated)"
            msg = build_message(d, config.TEST_INBOX_EMAIL or "test-inbox@example.invalid")
            (OUTBOX / f"draft_{draft_id}.eml").write_bytes(msg.as_bytes())
            status = "simulated"
    except Exception as e:
        status, err = "failed", str(e)[:300]
        log.warning("send failed for draft %s: %s", draft_id, err)
    with db.connect() as c:
        c.execute("UPDATE drafts SET send_status=?, send_mode=?, sent_to=?, sent_at=?, send_error=? WHERE id=?",
                  (status, mode, sent_to, datetime.now(timezone.utc).isoformat(timespec="seconds"), err, draft_id))
    return {"send_status": status, "send_mode": mode, "sent_to": sent_to, "error": err}
