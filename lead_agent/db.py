"""SQLite storage: 'Store all relevant data for ICP-fit companies in the database'."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date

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
    conn = sqlite3.connect(config.DB_PATH)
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
