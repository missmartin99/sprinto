"""Read real replies from Gmail. Only threads we started, only messages from the one address we send to.

Needs the gmail.readonly permission:  python -m lead_agent.gmail_auth
"""
import base64
import logging
from datetime import datetime, timezone
import re
from email.utils import parseaddr

from . import agent, config, db, sender

log = logging.getLogger(__name__)


def partner() -> str:
    """The only address whose messages are read: the same one everything is sent to."""
    addr = {"test": config.TEST_INBOX_EMAIL, "evaluate": config.EVAL_INBOX_EMAIL}.get(config.EMAIL_MODE, "")
    return (addr or "").strip().lower()


def strip_quoted(text: str) -> str:
    """Keep what they just wrote, not our earlier email quoted underneath it."""
    text = re.split(r"\n\s*On [^\n]*(\n[^\n]*)?wrote:\s*\n|\n-{2,}\s*Original Message|\n_{8,}", "\n" + text.replace("\r", ""))[0]
    return "\n".join(line for line in text.split("\n") if not line.lstrip().startswith(">")).strip()


def plain_text(payload: dict) -> str:
    if payload.get("mimeType", "").startswith("text/plain") and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"] + "==").decode("utf-8", "replace")
    parts = [plain_text(p) for p in payload.get("parts", [])]
    return next((p for p in parts if p), "")


def sync(service=None) -> list[str]:
    """Process every new reply once. Nothing is sent: answers wait for approval."""
    who = partner()
    if not who:
        raise RuntimeError("Reading replies needs EMAIL_MODE=test or evaluate, with that inbox address set in .env")
    service = service or sender._gmail_service()
    with db.connect() as c:
        ours = {r["id"]: r["gmail_thread_id"] for r in c.execute("SELECT id, gmail_thread_id FROM drafts WHERE gmail_thread_id IS NOT NULL")}
        seen = {r[0] for r in c.execute("SELECT id FROM inbound")}
    agent.threads()
    done = []
    for draft_id, gmail_thread in ours.items():
        for msg in service.users().threads().get(userId="me", id=gmail_thread, format="full").execute().get("messages", []):
            headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
            frm = parseaddr(headers.get("from", ""))[1].lower()
            if msg["id"] in seen or "SENT" in msg.get("labelIds", []) and frm != who:
                continue
            bounced = frm.startswith(("mailer-daemon@", "postmaster@"))
            if frm != who and not bounced:
                continue
            text = strip_quoted(plain_text(msg["payload"]) or msg.get("snippet", ""))
            company = agent.get_thread(draft_id)["company"]
            if bounced:
                agent.mark_bounced(draft_id)
            elif text:
                agent.set_reply_header(draft_id, headers.get("message-id"))
                got = msg.get("internalDate")             # when Gmail received it: the start of the reply-time clock
                when = datetime.fromtimestamp(int(got) / 1000, timezone.utc).isoformat(timespec="milliseconds") if got else None
                agent.handle_reply(draft_id, text, when)  # raises if the model is down: not marked seen, retried later
            with db.connect() as c:
                c.execute("INSERT OR IGNORE INTO inbound (id, draft_id) VALUES (?,?)", (msg["id"], draft_id))
            done.append(f"{company}: {'bounce' if bounced else 'reply'} processed")
    return done
