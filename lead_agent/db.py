"""SQLite storage: 'Store all relevant data for ICP-fit companies in the database'."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    norm_name TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    domain TEXT,
    funding_stage TEXT,
    sector TEXT,
    source TEXT,
    source_url TEXT,
    first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date TEXT NOT NULL,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    icp_fit INTEGER NOT NULL,
    decision TEXT,
    score INTEGER,
    reasons TEXT,           -- JSON list
    evidence TEXT,          -- JSON list of {signal, quote, source}
    scraped TEXT,           -- JSON blob of raw scrape summary
    poc_name TEXT,
    poc_email TEXT,
    poc_role TEXT,
    poc_tier TEXT,
    poc_confidence INTEGER,
    poc_source TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    UNIQUE (run_date, company_id)
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL REFERENCES daily_records(id),
    created_at TEXT NOT NULL,
    to_name TEXT, to_role TEXT, to_tier TEXT, to_email TEXT,
    subject TEXT NOT NULL,         -- what the system produced (never overwritten)
    body TEXT NOT NULL,
    hook_quote TEXT, hook_source TEXT,
    flags TEXT,                    -- JSON list of rule violations the reviewer must see
    segment TEXT,
    context TEXT,                  -- JSON: stage, sector, tier, role, signals
    retrieved_ids TEXT,            -- JSON list of corrections that were shown to the model
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | edited | rejected
    final_subject TEXT, final_body TEXT, why_tags TEXT, why_note TEXT, reviewed_at TEXT,
    disagreement REAL,             -- 0 approved untouched, share of text changed if edited, 100 if rejected
    send_status TEXT, send_mode TEXT, sent_to TEXT, sent_at TEXT, send_error TEXT
);
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES drafts(id),
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,          -- edited | rejected
    segment TEXT, stage TEXT, sector TEXT, contact_tier TEXT, contact_role TEXT,
    triggers TEXT,                 -- JSON list of the signals in play
    situation TEXT,                -- the text that is embedded and searched
    before_subject TEXT, before_body TEXT, after_subject TEXT, after_body TEXT,
    changed_parts TEXT,            -- JSON list: subject / hook / body / cta
    why_tags TEXT, why_note TEXT,
    embedding TEXT                 -- JSON list of floats
);
CREATE TABLE IF NOT EXISTS loop_changes (     -- what was changed in the drafter, drawn on the disagreement graph
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    changed_at TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS threads (          -- the state object: one per sent first email
    draft_id INTEGER PRIMARY KEY REFERENCES drafts(id),
    reply_status TEXT NOT NULL DEFAULT 'no_reply',  -- no_reply|interested|not_interested|counter_proposed|opted_out|out_of_office
    calendar_checked INTEGER NOT NULL DEFAULT 0,
    times_proposed TEXT NOT NULL DEFAULT '[]',
    reply_round INTEGER NOT NULL DEFAULT 0,
    meeting_status TEXT NOT NULL DEFAULT 'unscheduled',  -- unscheduled|pending_confirmation|confirmed
    crm_logged INTEGER NOT NULL DEFAULT 0,
    followups_sent INTEGER NOT NULL DEFAULT 0,
    nudges_sent INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',            -- open|booked|handed_off|closed
    note TEXT, meeting_time TEXT, rejected_times TEXT NOT NULL DEFAULT '[]',
    last_outbound_at TEXT, not_before TEXT, created_at TEXT, scheduled_for TEXT, reply_header TEXT, calendar_event_id TEXT
);
CREATE TABLE IF NOT EXISTS messages (         -- every email after the first; each needs approval
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL REFERENCES drafts(id),
    kind TEXT NOT NULL,                             -- followup|proposal|nudge|confirmation
    subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL,   -- pending|sent|discarded
    flags TEXT, hook_quote TEXT, created_at TEXT NOT NULL, sent_at TEXT, send_error TEXT
);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INTEGER NOT NULL, at TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbound (id TEXT PRIMARY KEY, draft_id INTEGER NOT NULL);  -- replies already processed
CREATE TABLE IF NOT EXISTS hubspot_links (company_id INTEGER PRIMARY KEY, hs_company TEXT, hs_deal TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS suppressions (address TEXT PRIMARY KEY, reason TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS readings (          -- how the agent read each reply: label, reason, the exact words, timing
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL, at TEXT NOT NULL, reply_text TEXT NOT NULL,
    label TEXT, tool TEXT, reason TEXT, quote TEXT,
    received_at TEXT, answered_at TEXT, reply_seconds REAL
);
"""


def _compact(scraped: dict, limit: int = 20000) -> str:
    """JSON for storage; shrink page texts (never cut the JSON string itself, which would corrupt it)."""
    data = json.loads(json.dumps(scraped))
    for n in (3000, 1500, 800, 400, 150):
        out = json.dumps(data)
        if len(out) <= limit:
            return out
        for k, v in (data.get("pages") or {}).items():
            data["pages"][k] = v[:n]
        data["third_party"] = {k: str(v)[:n] for k, v in (data.get("third_party") or {}).items()}
    return json.dumps(data)


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init():
    with connect() as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(daily_records)")}
        if "poc_source" not in cols:
            c.execute("ALTER TABLE daily_records ADD COLUMN poc_source TEXT")
        if "decision" not in cols:  # migrate databases created before the decision column existed
            c.execute("ALTER TABLE daily_records ADD COLUMN decision TEXT")
        dcols = {r["name"] for r in c.execute("PRAGMA table_info(drafts)")}
        for col, kind in (("quantity", "REAL"), ("magnitude", "REAL"), ("gmail_thread_id", "TEXT"),
                          ("practice", "INTEGER NOT NULL DEFAULT 0"), ("round", "INTEGER NOT NULL DEFAULT 0")):
            if col not in dcols:
                c.execute(f"ALTER TABLE drafts ADD COLUMN {col} {kind}")
        if "scheduled_for" not in {r["name"] for r in c.execute("PRAGMA table_info(threads)")}:
            c.execute("ALTER TABLE threads ADD COLUMN scheduled_for TEXT")
        if "reply_header" not in {r["name"] for r in c.execute("PRAGMA table_info(threads)")}:
            c.execute("ALTER TABLE threads ADD COLUMN reply_header TEXT")
        if "calendar_event_id" not in {r["name"] for r in c.execute("PRAGMA table_info(threads)")}:
            c.execute("ALTER TABLE threads ADD COLUMN calendar_event_id TEXT")


def known_company_names() -> set[str]:
    with connect() as c:
        return {r["norm_name"] for r in c.execute("SELECT norm_name FROM companies")}


def upsert_company(co: dict) -> int:
    with connect() as c:
        c.execute(
            """INSERT OR IGNORE INTO companies
               (norm_name, name, domain, funding_stage, sector, source, source_url, first_seen)
               VALUES (?,?,?,?,?,?,?,?)""",
            (co["norm_name"], co["name"], co.get("domain"), co.get("funding_stage"),
             co.get("sector"), co.get("source"), co.get("source_url"), date.today().isoformat()),
        )
        return c.execute("SELECT id FROM companies WHERE norm_name=?", (co["norm_name"],)).fetchone()["id"]


def save_record(company_id: int, ev: dict, scraped: dict, poc: dict | None):
    poc = poc or {}
    with connect() as c:
        c.execute(
            """INSERT OR REPLACE INTO daily_records
               (run_date, company_id, icp_fit, decision, score, reasons, evidence, scraped,
                poc_name, poc_email, poc_role, poc_tier, poc_confidence, poc_source, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (date.today().isoformat(), company_id, int(ev["icp_fit"]), ev.get("decision"), ev.get("score"),
             json.dumps(ev.get("reasons", [])), json.dumps(ev.get("evidence", [])),
             _compact(scraped),
             poc.get("name"), poc.get("email"), poc.get("role"), poc.get("tier"), poc.get("confidence"), poc.get("source"),
             "borderline - review" if ev.get("decision") == "borderline"
             else "new" if poc.get("email") else "needs email" if poc.get("name") else ("no contact found" if ev["icp_fit"] else "new")),
        )


def daily_records(run_date: str | None = None, icp_only: bool = True) -> list[dict]:
    q = """SELECT r.*, c.name, c.domain, c.funding_stage, c.sector, c.source_url
           FROM daily_records r JOIN companies c ON c.id = r.company_id WHERE 1=1"""
    args: list = []
    if run_date:
        q += " AND r.run_date=?"
        args.append(run_date)
    if icp_only:
        q += " AND r.icp_fit=1"
    q += " ORDER BY r.run_date DESC, r.score DESC"
    with connect() as c:
        return [dict(r) for r in c.execute(q, args)]


def update_status(record_id: int, status: str):
    with connect() as c:
        c.execute("UPDATE daily_records SET status=? WHERE id=?", (status, record_id))


def set_domain(company_id: int, domain: str | None):
    with connect() as c:
        c.execute("UPDATE companies SET domain=? WHERE id=?", (domain, company_id))


def clock_offset() -> int:
    with connect() as c:
        r = c.execute("SELECT value FROM meta WHERE key='clock_offset_days'").fetchone()
    return int(r[0]) if r else 0


def set_clock_offset(days: int) -> None:
    """Demo clock: pretend this many days have passed, to see follow-ups without waiting."""
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('clock_offset_days', ?)", (str(days),))


def now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=clock_offset())


def person_key(email: str | None, name: str | None) -> str:
    return (email or name or "").strip().lower()


def is_blocked(email: str | None, name: str | None) -> bool:
    keys = [k for k in ((email or "").strip().lower(), (name or "").strip().lower()) if k]
    with connect() as c:
        return any(c.execute("SELECT 1 FROM suppressions WHERE address=?", (k,)).fetchone() for k in keys)


def get_meta(key: str, default: str = "") -> str:
    with connect() as c:
        r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_meta(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))


def new_session() -> None:
    """Start a fresh demo run: everything created from now on is shown on the Live page; earlier activity is kept but hidden."""
    with connect() as c:
        rec = c.execute("SELECT COALESCE(MAX(id),0) FROM daily_records").fetchone()[0]
        dr = c.execute("SELECT COALESCE(MAX(id),0) FROM drafts").fetchone()[0]
    set_meta("session_rec", str(rec))
    set_meta("session_draft", str(dr))
    set_meta("session_at", now().isoformat(timespec="seconds"))


def session_marks() -> tuple[int, int]:
    """(last record id, last draft id) from before the current run. (0, 0) shows everything."""
    return int(get_meta("session_rec", "0") or 0), int(get_meta("session_draft", "0") or 0)
