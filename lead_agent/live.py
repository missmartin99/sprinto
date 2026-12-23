"""Data for the Live page (Demo Day): eight panels, each a plain function so they are easy to test."""
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import agent, config, db, feedback, sender


def ist(iso: str | None, fmt: str = "%H:%M:%S") -> str:
    if not iso:
        return ""
    dt = datetime.fromisoformat(iso)
    dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(config.TIMEZONE)).strftime(fmt)


def target_address() -> str:
    """Where every email goes in the current mode (shown on the page, never editable)."""
    return {"evaluate": config.EVAL_INBOX_EMAIL, "test": config.TEST_INBOX_EMAIL}.get(config.EMAIL_MODE, "") or "(saved as files, nothing is sent)"


# 1 ---------------------------------------------------------------- ICP-fit companies
def icp_fit() -> list[dict]:
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("""
            SELECT r.id, r.score, r.reasons, r.evidence, r.poc_name, r.poc_role, r.poc_email, r.poc_tier, r.poc_source,
                   c.name, c.domain, c.funding_stage, c.source_url
            FROM daily_records r JOIN companies c ON c.id=r.company_id
            WHERE r.decision='qualify' AND r.id>? AND r.id IN (SELECT MAX(id) FROM daily_records GROUP BY company_id)
            ORDER BY r.score DESC, r.id DESC""", (db.session_marks()[0],))]
    for r in rows:
        r["why"] = (json.loads(r["reasons"] or "[]") or [""])[0]
        sources = []
        for ev in json.loads(r["evidence"] or "[]"):
            src = str(ev.get("source") or "")
            if src.startswith("http"):
                sources.append(src)
            elif src and r["domain"]:
                sources.append(f"https://{r['domain']}/{'' if src == 'home' else src}")
        if r["source_url"]:
            sources.append(r["source_url"])
        r["sources"] = list(dict.fromkeys(sources))[:3]
    return rows


# 3 ---------------------------------------------------------------- counters
def _mine(rows: list[dict], key: str = "draft_id") -> list[dict]:
    """Only what belongs to the current demo run."""
    dr = db.session_marks()[1]
    return [r for r in rows if r[key] > dr]


def counters() -> dict:
    dr = db.session_marks()[1]
    with db.connect() as c:
        first = c.execute("SELECT COUNT(*) FROM drafts WHERE id>? AND practice=0 AND send_status IN ('sent','simulated')", (dr,)).fetchone()[0]
        later = c.execute("SELECT COUNT(*) FROM messages WHERE draft_id>? AND status='sent'", (dr,)).fetchone()[0]
        replies = c.execute("SELECT COUNT(*) FROM readings WHERE draft_id>?", (dr,)).fetchone()[0]
        meetings = c.execute("SELECT COUNT(*) FROM threads WHERE draft_id>? AND meeting_status='confirmed'", (dr,)).fetchone()[0]
        avg = c.execute("SELECT AVG(reply_seconds) FROM readings WHERE draft_id>? AND reply_seconds IS NOT NULL", (dr,)).fetchone()[0]
    return {"emails": first + later, "replies": replies, "meetings": meetings, "avg_seconds": avg}


# 4 ---------------------------------------------------------------- conversations
def conversations() -> list[dict]:
    out = []
    last = {}
    for rd in _mine(agent.readings()):
        last[rd["draft_id"]] = rd
    for t in _mine(agent.threads()):
        sent = len(agent.messages(t["draft_id"], "sent"))
        rd = last.get(t["draft_id"])
        out.append({"draft_id": t["draft_id"], "company": t["company"], "contact": t["to_name"], "emails": 1 + sent,
                    "label": rd["label"] if rd else "Awaiting reply", "status": t["status"], "note": t["note"],
                    "pending": len(agent.messages(t["draft_id"], "pending"))})
    return out


def chain(draft_id: int) -> list[dict]:
    """Every email in one conversation, oldest first: ours and theirs."""
    with db.connect() as c:
        d = dict(c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone())
    items = [{"who": "Agent to prospect", "at": d["sent_at"], "text": d["final_body"] or d["body"], "kind": "first email"}]
    for m in agent.messages(draft_id, "sent"):
        items.append({"who": "Agent to prospect", "at": m["sent_at"], "text": m["body"], "kind": m["kind"]})
    for rd in agent.readings(draft_id):
        items.append({"who": "Prospect to agent", "at": rd["received_at"] or rd["at"], "text": rd["reply_text"], "kind": "reply"})
    return sorted([i for i in items if i["at"]], key=lambda i: datetime.fromisoformat(i["at"]).replace(
        tzinfo=datetime.fromisoformat(i["at"]).tzinfo or timezone.utc))


# 5 ---------------------------------------------------------------- the agent's reading
def latest_reading(draft_id: int | None = None) -> dict | None:
    rs = agent.readings(draft_id) if draft_id else _mine(agent.readings())
    return rs[-1] if rs else None


# 6 ---------------------------------------------------------------- action log
def action_log(limit: int = 14) -> list[dict]:
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("""
            SELECT e.id, e.at, e.text, co.name AS company FROM events e
            JOIN drafts d ON d.id=e.draft_id JOIN daily_records r ON r.id=d.record_id JOIN companies co ON co.id=r.company_id
            WHERE e.draft_id>? ORDER BY e.id DESC LIMIT ?""", (db.session_marks()[1], limit))]
    for r in rows:
        r["text"] = re.sub(r"^Reply received: .*", "Reply received", r["text"])      # the words live in panel 4 and 5
    return rows


# 7 ---------------------------------------------------------------- meetings
def meetings() -> list[dict]:
    out = []
    for t in _mine(agent.threads()):
        if t["meeting_status"] != "confirmed" or not t["meeting_time"]:
            continue
        invited = any("Calendar invite sent" in e["text"] or "confirmation sent" in e["text"] for e in agent.events(t["draft_id"]))
        out.append({"company": t["company"], "contact": t["to_name"],
                    "when": f"{agent.local(datetime.fromisoformat(t['meeting_time'])):%a %d %b, %H:%M}",
                    "invite": "Sent" if invited else "Not yet"})
    return out


# 8 ---------------------------------------------------------------- disagreement
def disagreement() -> dict:
    hist = _mine(feedback.history(), "id")
    vals = [h["disagreement"] for h in hist if h.get("disagreement") is not None]
    return {"n": len(vals), "average": (sum(vals) / len(vals)) if vals else None, "points": vals}


def review_queue() -> list[dict]:
    """First emails waiting for your Send click (practice drafts are not shown here)."""
    with db.connect() as c:
        return [dict(r) for r in c.execute("""SELECT d.*, c.name AS company FROM drafts d JOIN daily_records r ON r.id=d.record_id
                    JOIN companies c ON c.id=r.company_id WHERE d.status='pending' AND d.practice=0 AND d.id>? ORDER BY d.id""", (db.session_marks()[1],))]
