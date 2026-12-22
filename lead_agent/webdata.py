"""Optional outside data sources for the scraper: Tavily (search + page text) and Apify (browser crawl).

Both are OFF unless enabled in .env, both have free plans with no card, and both stop at the limit instead of billing.
To protect the free allowances every call is counted: a per-run cap and a per-month cap (kept in the meta table).
Only company names and website domains are ever sent. Failures never break a run: they return nothing."""
import logging
import re
from datetime import datetime

import requests

from . import config, db

log = logging.getLogger(__name__)
_run_calls = {"tavily": 0, "apify": 0}


def tavily_on() -> bool:
    return bool(config.TAVILY_ENABLED and config.TAVILY_API_KEY and not config.MOCK_MODE)


def apify_on() -> bool:
    return bool(config.APIFY_ENABLED and config.APIFY_TOKEN and not config.MOCK_MODE)


def reset_run() -> None:
    _run_calls.update(tavily=0, apify=0)


def _allow(service: str) -> bool:
    """Count a call against the run cap and the month cap. False means 'do not call'."""
    run_cap, month_cap = ((config.TAVILY_RUN_CAP, config.TAVILY_MONTH_CAP) if service == "tavily"
                          else (config.APIFY_RUN_CAP, config.APIFY_MONTH_CAP))
    if _run_calls[service] >= run_cap:
        return False
    key = f"{service}_used_{datetime.now().strftime('%Y-%m')}"
    with db.connect() as c:
        r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        used = int(r[0]) if r else 0
        if used >= month_cap:
            log.warning("%s monthly cap reached (%s): skipping", service, month_cap)
            return False
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(used + 1)))
    _run_calls[service] += 1
    return True


def usage() -> dict:
    ym = datetime.now().strftime("%Y-%m")
    with db.connect() as c:
        rows = dict(c.execute("SELECT key, value FROM meta WHERE key IN (?, ?)",
                              (f"tavily_used_{ym}", f"apify_used_{ym}")).fetchall())
    return {"tavily": int(rows.get(f"tavily_used_{ym}", 0)), "apify": int(rows.get(f"apify_used_{ym}", 0))}


def _tavily(path: str, body: dict) -> dict | None:
    try:
        r = requests.post(f"https://api.tavily.com/{path}", json=body, timeout=30,
                          headers={"Authorization": f"Bearer {config.TAVILY_API_KEY}"})
        if r.status_code != 200:
            log.warning("tavily %s -> HTTP %s", path, r.status_code)
            return None
        return r.json()
    except Exception as e:
        log.warning("tavily %s failed: %s", path, e)
        return None


def tavily_search(query: str, must_mention: str | None = None, max_results: int = 4) -> list[dict]:
    """[{title, url, content}]. If must_mention is given (the company's website domain, not its name: names like
    "Bites" are ordinary words), keeps only results whose text or URL contains it."""
    if not tavily_on() or not _allow("tavily"):
        return []
    data = _tavily("search", {"query": query, "max_results": max_results, "search_depth": "basic"})
    out = []
    for h in (data or {}).get("results", []):
        text = f"{h.get('title', '')} {h.get('content', '')} {h.get('url', '')}"
        if must_mention and must_mention.lower() not in text.lower():
            continue
        out.append({"title": h.get("title", ""), "url": h.get("url", ""), "content": (h.get("content") or "")[:500]})
    return out


def tavily_extract(url: str) -> str | None:
    """Readable text of one page (works for many JavaScript sites)."""
    if not tavily_on() or not _allow("tavily"):
        return None
    data = _tavily("extract", {"urls": [url]})
    res = (data or {}).get("results") or []
    return (res[0].get("raw_content") or None) if res else None


def apify_crawl(url: str, max_pages: int = 4) -> dict[str, str]:
    """Browser-based crawl of a site: {page url: text}. Last-resort fallback; each run uses free credit."""
    if not apify_on() or not _allow("apify"):
        return {}
    try:
        r = requests.post(
            "https://api.apify.com/v2/acts/apify~website-content-crawler/run-sync-get-dataset-items",
            params={"token": config.APIFY_TOKEN, "timeout": 90},
            json={"startUrls": [{"url": url}], "maxCrawlPages": max_pages, "maxCrawlDepth": 1,
                  "crawlerType": "playwright:adaptive"}, timeout=120)
        if r.status_code not in (200, 201):
            log.warning("apify -> HTTP %s", r.status_code)
            return {}
        return {i["url"]: i.get("text", "") for i in r.json() if i.get("url") and i.get("text")}
    except Exception as e:
        log.warning("apify failed: %s", e)
        return {}


def label_for(url: str) -> str:
    """Map a crawled URL to the scraper's page labels."""
    path = re.sub(r"^https?://[^/]+", "", url).lower()
    for label in ("security", "trust", "compliance", "enterprise", "careers", "pricing", "blog", "news"):
        if label in path:
            return label
    return "home" if path in ("", "/") else "other"
