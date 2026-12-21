"""The feedback loop around the human gate: CAPTURE, STORE, RETRIEVE, MEASURE.

A correction = what the system produced + what the human sent instead + enough context to recognise the next
situation it applies to (stage, sector, contact role, the signals that were in play, and WHY it was changed).
Edit and context are stored in one row so they can never be separated.
"""
import difflib
import json
import logging
import math
import re
from collections import Counter
from datetime import datetime, timezone

from . import config, db

log = logging.getLogger(__name__)

WHY_TAGS = ["too generic", "too pushy", "wrong angle / hook", "factual error", "wrong person",
            "already a customer", "tone", "too long", "other"]
STYLE_TAGS = {"too generic", "too pushy", "tone", "too long"}     # about the writing: applies to every contact
TARGETING_TAGS = {"wrong person", "already a customer"}           # about who we picked: nothing to teach the writer


# ---------------------------------------------------------------- segments and context
def segment_of(tier: str | None) -> str:
    """The segment filter used at retrieval time: what kind of contact the email is for."""
    t = (tier or "").lower()
    if t.startswith("compliance"):
        return "compliance"
    if t.startswith("relevant vp"):
        return "vp"
    if t.startswith("cto"):
        return "cto"
    if t.startswith("ceo"):
        return "ceo"
    return "other"


def situation_text(ctx: dict) -> str:
    """The situation a correction applies to. This is what gets embedded and searched, not the edit itself."""
    return (f"{ctx.get('stage') or ''}; {ctx.get('sector') or ''}; contact: {ctx.get('role') or ''}, "
            f"{ctx.get('segment') or ''}; signals: {'; '.join(ctx.get('signals') or [])}")


# ---------------------------------------------------------------- measuring the gap
def _words(text: str) -> list[str]:
    return re.findall(r"\S+", text or "")


def _content(subject: str, body: str) -> str:
    """Subject and body without the fixed opt-out line and sign-off, which nobody is judging."""
    return f"{subject or ''}\n{(body or '').split(chr(10) + 'If this isn' + chr(39) + 't relevant')[0]}".strip()


def measure(before_subject: str, before_body: str, status: str, after_subject: str | None = None,
            after_body: str | None = None) -> tuple[float, float, float | None]:
    """(score, quantity, magnitude), each 0-100. Quantity: share of words changed. Magnitude: how far the meaning
    moved (embedding distance). Approved untouched is 0, rejected is 100. Magnitude is None if it could not be
    measured, and the score is then quantity alone."""
    if status == "approved":
        return 0.0, 0.0, 0.0
    if status == "rejected":
        return 100.0, 100.0, 100.0
    before = _content(before_subject, before_body)
    after = _content(after_subject or before_subject, after_body or before_body)
    quantity = round((1 - difflib.SequenceMatcher(None, _words(before), _words(after), autojunk=False).ratio()) * 100, 1)
    if before == after:
        return 0.0, 0.0, 0.0
    try:
        va, vb = _embed([before, after])
    except Exception as e:
        log.warning("could not measure magnitude, using quantity only: %s", e)
        return quantity, quantity, None
    magnitude = round(min(max(1 - _cos(va, vb), 0.0) / config.MAGNITUDE_SPAN, 1.0) * 100, 1)
    score = config.SCORE_WEIGHT_QUANTITY * quantity + config.SCORE_WEIGHT_MAGNITUDE * magnitude
    return round(score, 1), quantity, magnitude


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def changed_parts(bs: str, bb: str, asub: str, ab: str) -> list[str]:
    """Which parts of the email the human changed: subject, hook (first sentence after the greeting),
    cta (last sentence before the sign-off) and body (everything in between)."""
    def parts(body: str) -> dict:
        body = re.split(r"If this isn't relevant", body or "")[0]        # ignore the fixed opt-out line and sign-off
        s = _sentences(body)
        s = [x for x in s if not re.match(r"^(hi|hello|dear)\b", x, re.I) or len(x.split()) > 4]
        return {"hook": s[:1], "cta": s[-1:] if len(s) > 1 else [], "body": s[1:-1]}
    pb, pa = parts(bb), parts(ab)
    out = ["subject"] if (bs or "").strip() != (asub or "").strip() else []
    for k in ("hook", "body", "cta"):
        if " ".join(pb[k]).strip() != " ".join(pa[k]).strip():
            out.append(k)
    return out


# ---------------------------------------------------------------- embeddings
def _embed(texts: list[str]) -> list[list[float]]:
    if config.MOCK_MODE:
        return [_hash_embed(t) for t in texts]
    from . import llm
    resp = llm._openai().embeddings.create(model=config.EMBED_MODEL, input=texts)
    return [d.embedding for d in resp.data]


def _hash_embed(text: str, dim: int = 64) -> list[float]:
    """Offline stand-in used in mock mode and tests: a hashed bag of words."""
    v = [0.0] * dim
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        v[hash(w) % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _cos(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


# ---------------------------------------------------------------- CAPTURE + STORE
def record_review(draft_id: int, status: str, final_subject: str | None = None, final_body: str | None = None,
                  why_tags: list[str] | None = None, why_note: str = "") -> dict:
    """Save the reviewer's decision on a draft. status: approved | edited | rejected.
    Edits and rejections also become a stored correction (before/after + context + why)."""
    assert status in ("approved", "edited", "rejected")
    with db.connect() as c:
        d = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if d is None:
            raise KeyError(f"draft {draft_id} not found")
        if d["status"] != "pending":
            raise ValueError(f"draft {draft_id} was already reviewed ({d['status']})")
        d = dict(d)
    fs, fb = (final_subject or d["subject"]), (final_body or d["body"])
    if status == "edited" and (fs.strip(), fb.strip()) == (d["subject"].strip(), d["body"].strip()):
        status = "approved"            # nothing actually changed
    if status in ("edited", "rejected") and not (why_tags or why_note.strip()):
        raise ValueError("a reason is required for an edit or a rejection (it is what makes the correction usable)")
    score, quantity, magnitude = measure(d["subject"], d["body"], status, fs, fb)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ctx = json.loads(d["context"] or "{}")
    corr_id = None
    with db.connect() as c:
        c.execute("""UPDATE drafts SET status=?, final_subject=?, final_body=?, why_tags=?, why_note=?, reviewed_at=?,
                     disagreement=?, quantity=?, magnitude=? WHERE id=?""",
                  (status, fs, fb, json.dumps(why_tags or []), why_note.strip(), now, score, quantity, magnitude, draft_id))
        if status in ("edited", "rejected"):
            sit = situation_text(ctx)
            try:
                emb = json.dumps(_embed([f"{sit}\nWhy: {' '.join(why_tags or [])} {why_note}"])[0])
            except Exception as e:     # keyword search still works without an embedding
                log.warning("embedding failed for correction (draft %s): %s", draft_id, e)
                emb = None
            parts = changed_parts(d["subject"], d["body"], fs, fb) if status == "edited" else ["subject", "hook", "body", "cta"]
            cur = c.execute("""INSERT INTO corrections (draft_id, created_at, action, segment, stage, sector, contact_tier,
                    contact_role, triggers, situation, before_subject, before_body, after_subject, after_body,
                    changed_parts, why_tags, why_note, embedding) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                               (draft_id, now, status, d["segment"], ctx.get("stage"), ctx.get("sector"), d["to_tier"],
                                d["to_role"], json.dumps(ctx.get("signals") or []), sit, d["subject"], d["body"],
                                fs if status == "edited" else None, fb if status == "edited" else None,
                                json.dumps(parts), json.dumps(why_tags or []), why_note.strip(), emb))
            corr_id = cur.lastrowid
    return {"status": status, "disagreement": score, "quantity": quantity, "magnitude": magnitude, "correction_id": corr_id}


# ---------------------------------------------------------------- RETRIEVE
def _tok(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2]


def _bm25(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(docs)
    avg = sum(map(len, docs)) / n if n else 0
    df = Counter(w for d in docs for w in set(d))
    out = []
    for d in docs:
        tf, score = Counter(d), 0.0
        for w in query:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                score += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / (avg or 1)))
        out.append(score)
    return out


def retrieve(ctx: dict, k: int | None = None, floor: float | None = None, now: datetime | None = None) -> list[dict]:
    """Top-k past corrections for a new situation. Filter by segment, then hybrid search (BM25 for exact words +
    embeddings for meaning), recency-weighted. Anything below the score floor is dropped: no padding."""
    k, floor = k or config.RETRIEVE_K, config.RETRIEVE_FLOOR if floor is None else floor
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM corrections WHERE segment=?", (ctx.get("segment"),))]
    rows = [r for r in rows if not _targeting_only(r)]
    if not rows:
        return []
    query = situation_text(ctx)
    try:
        qv = _embed([query])[0]
    except Exception as e:
        log.warning("query embedding failed, keyword-only retrieval: %s", e)
        qv = None
    docs = [_tok(f"{r['situation']} {r['why_tags']} {r['why_note']}") for r in rows]
    bm = _bm25(_tok(query), docs)
    top = max(bm) or 1.0
    now = now or datetime.now(timezone.utc)
    scored = []
    for r, b in zip(rows, bm):
        cos = _cos(qv, json.loads(r["embedding"])) if (qv and r["embedding"]) else None
        sem = max(0.0, (cos - config.EMBED_BASELINE) / (1 - config.EMBED_BASELINE)) if cos is not None else None
        base = 0.6 * sem + 0.4 * (b / top) if sem is not None else (b / top)
        age = max((now - datetime.fromisoformat(r["created_at"])).days, 0)
        recency = 0.5 ** (age / config.RECENCY_HALF_LIFE_DAYS)
        r["score"] = round(base * (0.7 + 0.3 * recency), 3)
        r["semantic"] = None if cos is None else round(cos, 3)
        scored.append(r)
    return sorted([r for r in scored if r["score"] >= floor], key=lambda r: -r["score"])[:k]


def _tags(row: dict) -> set[str]:
    return set(json.loads(row["why_tags"] or "[]"))


def _targeting_only(row: dict) -> bool:
    tags = _tags(row)
    return bool(tags) and tags <= TARGETING_TAGS


def lesson(row: dict) -> str:
    return row["why_note"] or ", ".join(sorted(_tags(row)))


def style_notes(limit: int = 5) -> list[dict]:
    """The newest distinct writing-style corrections from any segment."""
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM corrections ORDER BY id DESC")]
    out, seen = [], set()
    for r in rows:
        if _tags(r) & STYLE_TAGS and lesson(r).lower() not in seen:
            seen.add(lesson(r).lower())
            out.append(r)
    return out[:limit]


# ---------------------------------------------------------------- MEASURE
def weekly_scores() -> list[dict]:
    """Per week and segment: reviewed outputs, edit rate, rejection rate, average disagreement (0-100, lower is better).
    A score is marked shown only once there are enough reviewed drafts; it is flagged when above the level."""
    with db.connect() as c:
        rows = c.execute("""SELECT strftime('%Y-W%W', reviewed_at) AS week, segment, COUNT(*) AS n,
                AVG(disagreement) AS avg_d, AVG(status='edited') AS edit_rate, AVG(status='rejected') AS reject_rate
                FROM drafts WHERE status != 'pending' GROUP BY week, segment ORDER BY week DESC, segment""").fetchall()
    out = []
    for r in rows:
        r = dict(r)
        r["shown"] = r["n"] >= config.DISAGREEMENT_MIN_N
        r["flag"] = r["shown"] and r["avg_d"] > config.DISAGREEMENT_FLAG
        out.append(r)
    return out


def history() -> list[dict]:
    """Every reviewed draft in time order, with the rolling average that shows the trend."""
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("""SELECT d.id, d.reviewed_at, d.status, d.segment, d.disagreement, d.quantity,
                d.magnitude, d.round, co.name AS company FROM drafts d JOIN daily_records r ON r.id=d.record_id
                JOIN companies co ON co.id=r.company_id WHERE d.status != 'pending' ORDER BY d.reviewed_at, d.id""")]
    for i, r in enumerate(rows):
        window = rows[max(0, i + 1 - config.TREND_WINDOW): i + 1]
        r["n"] = i + 1
        r["trend"] = round(sum(x["disagreement"] for x in window) / len(window), 1)
    return rows


def by_round() -> list[dict]:
    """Average disagreement per practice round (round 0 = emails reviewed before the first round)."""
    out = {}
    for r in history():
        out.setdefault(r["round"], []).append(r)
    return [{"round": n, "name": f"Round {n}" if n else "Start", "n": len(rows),
             "average": round(sum(x["disagreement"] for x in rows) / len(rows), 1),
             "untouched": sum(x["status"] == "approved" for x in rows)} for n, rows in sorted(out.items())]


def log_change(note: str, when: str | None = None) -> None:
    """Record what was changed in the drafter, so the graph can show its effect."""
    if not note.strip():
        raise ValueError("describe the change")
    when = when or datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.connect() as c:
        c.execute("INSERT INTO loop_changes (changed_at, note) VALUES (?,?)", (when, note.strip()))


def changes() -> list[dict]:
    """Logged changes, each numbered and placed after the reviews that came before it."""
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM loop_changes ORDER BY changed_at, id")]
        times = [r[0] for r in c.execute("SELECT reviewed_at FROM drafts WHERE status != 'pending'")]
    for i, r in enumerate(rows, 1):
        r["label"] = f"C{i}"
        r["after_n"] = sum(t <= r["changed_at"] for t in times)
    return rows


def overall() -> dict:
    with db.connect() as c:
        r = c.execute("""SELECT COUNT(*) AS n, AVG(disagreement) AS avg_d, AVG(status='edited') AS edit_rate,
                AVG(status='rejected') AS reject_rate FROM drafts WHERE status != 'pending'""").fetchone()
        pend = c.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]
        mem = c.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]
    return {**dict(r), "pending": pend, "corrections": mem}
