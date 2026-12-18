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


def disagreement(before_subject: str, before_body: str, status: str, after_subject: str | None = None,
                 after_body: str | None = None) -> float:
    """0 = approved untouched, share of text changed (0-100) if edited, 100 if rejected."""
    if status == "approved":
        return 0.0
    if status == "rejected":
        return 100.0
    a = _words(f"{before_subject} {before_body}")
    b = _words(f"{after_subject or before_subject} {after_body or before_body}")
    return round((1 - difflib.SequenceMatcher(None, a, b).ratio()) * 100, 1)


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
    score = disagreement(d["subject"], d["body"], status, fs, fb)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ctx = json.loads(d["context"] or "{}")
    corr_id = None
    with db.connect() as c:
        c.execute("""UPDATE drafts SET status=?, final_subject=?, final_body=?, why_tags=?, why_note=?, reviewed_at=?,
                     disagreement=? WHERE id=?""",
                  (status, fs, fb, json.dumps(why_tags or []), why_note.strip(), now, score, draft_id))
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
    return {"status": status, "disagreement": score, "correction_id": corr_id}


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


def overall() -> dict:
    with db.connect() as c:
        r = c.execute("""SELECT COUNT(*) AS n, AVG(disagreement) AS avg_d, AVG(status='edited') AS edit_rate,
                AVG(status='rejected') AS reject_rate FROM drafts WHERE status != 'pending'""").fetchone()
        pend = c.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]
        mem = c.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]
    return {**dict(r), "pending": pend, "corrections": mem}
