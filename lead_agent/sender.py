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

from . import config, db, hubspot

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
    if draft.get("invite"):
        msg.add_attachment(draft["invite"].encode(), maintype="text", subtype="calendar", filename="invite.ics")
    return msg


def evaluator_address() -> str:
    """The one address evaluation mode may write to. Refused if it belongs to any company we found."""
    addr = (config.EVAL_INBOX_EMAIL or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", addr):
        raise RuntimeError("EVAL_INBOX_EMAIL is not set to a valid address")
    with db.connect() as c:
        prospects = {(r[0] or "").lower() for r in c.execute("SELECT poc_email FROM daily_records")}
        domains = {(r[0] or "").lower() for r in c.execute("SELECT domain FROM companies")}
    if addr in prospects or addr.split("@")[1] in domains:
        raise RuntimeError("EVAL_INBOX_EMAIL belongs to a prospect company: refusing to send")
    return addr


def build_clean_message(draft: dict, to_addr: str) -> EmailMessage:
    """What the evaluator sees: the email as written, with no test banner and no prospect address."""
    msg = EmailMessage()
    msg["To"] = to_addr
    msg["Subject"] = draft["final_subject"] or draft["subject"]
    msg.set_content(draft["final_body"] or draft["body"])
    if draft.get("reply_header"):
        msg["In-Reply-To"] = msg["References"] = draft["reply_header"]
    if draft.get("invite"):
        msg.add_attachment(draft["invite"].encode(), maintype="text", subtype="calendar", filename="invite.ics")
    return msg


def token_problem() -> str | None:
    """Plain-words reason the Gmail token cannot be used, or None if it looks fine. Never shows the contents."""
    import json
    f = Path(TOKEN_FILE)
    if not f.exists():
        return f"{TOKEN_FILE} is missing on this server. Add it as a Secret File."
    raw = f.read_text().strip()
    if not raw:
        return f"{TOKEN_FILE} on this server is EMPTY. Paste the full contents of your local gmail_token.json into the Secret File."
    try:
        d = json.loads(raw)
    except ValueError:
        return f"{TOKEN_FILE} on this server is not valid JSON. Paste the whole file again, from the first {{ to the last }}."
    if "installed" in d or "web" in d:
        return f"{TOKEN_FILE} holds the wrong file (credentials.json). Paste gmail_token.json instead."
    if not d.get("refresh_token"):
        return f"{TOKEN_FILE} has no refresh_token. Run python -m lead_agent.gmail_auth locally and paste the new file."
    return None


def _gmail_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    if not Path(TOKEN_FILE).exists():
        raise RuntimeError(f"{TOKEN_FILE} not found. Run:  python -m lead_agent.gmail_auth  (needs credentials.json)")
    if (why := token_problem()):
        raise RuntimeError(why)
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)     # use whatever scopes were approved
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
    if d["practice"]:
        return {"send_status": "practice", "note": "practice drafts are reviewed, never sent"}
    if d["send_status"] in ("sent", "simulated"):
        return {"send_status": d["send_status"], "note": "already sent"}
    if db.is_blocked(d["to_email"], d["to_name"]):
        raise ValueError(f"{d['to_name']} is blocked: nothing can be sent to them")
    res = _deliver(d, f"draft_{draft_id}", service)
    with db.connect() as c:
        c.execute("UPDATE drafts SET send_status=?, send_mode=?, sent_to=?, sent_at=?, send_error=?, gmail_thread_id=? WHERE id=?",
                  (res["send_status"], res["send_mode"], res["sent_to"], db.now().isoformat(timespec="seconds"),
                   res["error"], res.pop("thread_id"), draft_id))
        if res["send_status"] in ("sent", "simulated"):      # CRM: never move a lead backwards
            c.execute("UPDATE daily_records SET status='contacted' WHERE id=? AND status IN ('new','needs email')", (d["record_id"],))
    hubspot.sync_quietly()
    return res


def send_message(message: dict, service=None, reply_header: str | None = None, invite: str | None = None) -> dict:
    """A follow-up, time proposal or confirmation, in the first email's thread. Test inbox only, like everything."""
    with db.connect() as c:
        d = dict(c.execute("SELECT * FROM drafts WHERE id=?", (message["draft_id"],)).fetchone())
    res = _deliver({**d, "final_subject": message["subject"], "final_body": message["body"],
                    "reply_header": reply_header, "invite": invite},
                   f"message_{message['id']}", service, d["gmail_thread_id"])
    res.pop("thread_id")
    return res


def _deliver(d: dict, name: str, service=None, thread_id: str | None = None) -> dict:
    mode, err, sent_to, new_thread = config.EMAIL_MODE, None, None, None
    try:
        if mode in ("test", "evaluate"):
            if mode == "test" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", config.TEST_INBOX_EMAIL or ""):
                raise RuntimeError("TEST_INBOX_EMAIL is not set to a valid address")
            if mode == "evaluate":
                sent_to = evaluator_address()
                msg = build_clean_message(d, sent_to)
            else:
                sent_to = config.TEST_INBOX_EMAIL
                msg = build_message(d, sent_to)
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
            body = {"raw": raw, **({"threadId": thread_id} if thread_id else {})}
            res = (service or _gmail_service()).users().messages().send(userId="me", body=body).execute()
            new_thread = res.get("threadId") if isinstance(res, dict) else None
            status = "sent"
        else:                                   # simulate: write the exact message that would be sent
            mode = "simulate"
            OUTBOX.mkdir(exist_ok=True)
            sent_to = config.TEST_INBOX_EMAIL or "(simulated)"
            msg = build_message(d, config.TEST_INBOX_EMAIL or "test-inbox@example.invalid")
            (OUTBOX / f"{name}.eml").write_bytes(msg.as_bytes())
            status = "simulated"
    except Exception as e:
        status, err = "failed", str(e)[:300]
        log.warning("send failed for %s: %s", name, err)
    return {"send_status": status, "send_mode": mode, "sent_to": sent_to, "error": err, "thread_id": new_thread}
