"""Read real replies from Gmail. Only threads we started, only messages from the one address we send to.

Needs the gmail.readonly permission:  python -m lead_agent.gmail_auth
"""
import base64
import json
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


def _process(msg: dict, draft_id: int, who: str, seen: set) -> str | None:
    """Handle one Gmail message for one conversation. Returns a log line, or None if it was not a reply to us."""
    headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
    frm = parseaddr(headers.get("from", ""))[1].lower()
    if msg["id"] in seen or "SENT" in msg.get("labelIds", []) and frm != who:
        return None
    bounced = frm.startswith(("mailer-daemon@", "postmaster@"))
    if frm != who and not bounced:
        return None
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
    seen.add(msg["id"])
    return f"{company}: {'bounce' if bounced else 'reply'} processed"


def _match(msg: dict, drafts: list[dict]) -> int | None:
    """A reply that arrived outside our thread: match it to a conversation by subject, then by the company named in it."""
    headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
    subj = re.sub(r"^(re|fwd?):\s*", "", headers.get("subject", ""), flags=re.I).strip().lower()
    for d in drafts:
        if subj and subj == (d["subject"] or "").strip().lower():
            return d["id"]
    text = (plain_text(msg["payload"]) or msg.get("snippet", "")).lower() + " " + subj
    hits = [d["id"] for d in drafts if d["company"].lower() in text]
    return hits[0] if len(hits) == 1 else None


def sync(service=None) -> list[str]:
    """Process every new reply once. Replies are read inside the threads we started, and also from the evaluator's address
    anywhere in the inbox (matched to a conversation by subject or company name), in case the bot starts a new thread."""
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
            line = _process(msg, draft_id, who, seen)
            if line:
                done.append(line)
    stray = 0
    try:                                           # fallback: messages from the evaluator that are not in our threads
        known = set(ours.values())
        listed = service.users().messages().list(userId="me", q=f"from:{who} newer_than:2d", maxResults=20).execute().get("messages", [])
        with db.connect() as c:
            drafts = [dict(r) for r in c.execute("""SELECT d.id, COALESCE(d.final_subject, d.subject) AS subject, co.name AS company
                       FROM drafts d JOIN daily_records r ON r.id=d.record_id JOIN companies co ON co.id=r.company_id
                       WHERE d.gmail_thread_id IS NOT NULL ORDER BY d.id DESC""")]
        for ref in listed:
            if ref["id"] in seen:
                continue
            msg = service.users().messages().get(userId="me", id=ref["id"], format="full").execute()
            if msg.get("threadId") in known:
                continue
            stray += 1
            did = _match(msg, drafts)
            if did is not None and (line := _process(msg, did, who, seen)):
                done.append(line + " (found outside the thread)")
    except Exception as e:                          # the fallback must never break the main path
        log.info("fallback inbox scan skipped: %s", e)
    db.set_meta("inbox_diag", json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "threads": len(ours),
                                           "from_evaluator_unmatched": stray, "partner": who}))
    return done
