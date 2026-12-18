"""PROCESSING: 'Scrape & collect data for the 10 shortlisted companies'.

Sources per the map: company website, G2, Indeed, Wellfound, Greenhouse.
G2 / Indeed / Wellfound actively block bots, so those are best effort: if blocked we record
that fact instead of failing. Greenhouse has a public JSON API that works well.
"""
import logging
import re
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

from . import config, mock_data
from .llm import normalize

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": config.USER_AGENT}
SITE_PATHS = {"home": "", "security": "/security", "trust": "/trust", "compliance": "/compliance",
              "enterprise": "/enterprise", "careers": "/careers", "pricing": "/pricing",
              "trust_center": "/trust-center", "blog": "/blog", "news": "/news"}


def _get(url: str) -> str | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=config.HTTP_TIMEOUT)
        return r.text if r.status_code == 200 else None
    except requests.RequestException:
        return None


def _text(html: str, limit: int = 3000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()[:limit]


def _company_site(domain: str) -> dict:
    pages = {}
    for label, path in SITE_PATHS.items():
        html = _get(f"https://{domain}{path}")
        if html:
            pages[label] = _text(html)
    return pages


_PARKED = ("for sale", "buy this domain", "domain is available", "domain may be for sale", "this domain", "parked",
           "make an offer", "premium domain", "domain name is for sale")


def _site_matches(domain: str, name: str) -> bool:
    """True if the homepage at `domain` is a live site that mentions the company (not a parked/for-sale page)."""
    html = _get(f"https://{domain}")
    if not html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string if soup.title and soup.title.string else ""
    text = _text(html, 6000)
    low = f"{title} {text}".lower()
    if any(p in low[:1500] for p in _PARKED) or len(text) < 200:
        return False
    return normalize(name) in normalize(f"{title} {text}")


def resolve_domain(name: str, given: str | None) -> str | None:
    """Verify the LLM-supplied domain; if missing or wrong, try likely domains for the company name."""
    slug = normalize(name)
    candidates = ([given.lower().removeprefix("www.")] if given else []) + [
        f"{slug}.com", f"{slug}.io", f"{slug}.ai", f"get{slug}.com", f"{slug}hq.com", f"{slug}.co", f"use{slug}.com"]
    for d in dict.fromkeys(candidates):
        if _site_matches(d, name):
            return d
    return None


def _greenhouse_jobs(name: str) -> list[str]:
    for slug in {normalize(name), name.lower().replace(" ", "-")}:
        try:
            r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", timeout=config.HTTP_TIMEOUT)
            if r.status_code == 200:
                return [j["title"] for j in r.json().get("jobs", [])][:80]
        except (requests.RequestException, ValueError):
            pass
    return []


def _best_effort(url: str) -> str | None:
    html = _get(url)
    return _text(html, 1500) if html else None


def _keyword_hits(blob: str) -> dict:
    blob = blob.lower()
    return {sig: sum(blob.count(k) for k in kws) for sig, kws in config.SIGNAL_KEYWORDS.items()}


def scrape_company(co: dict) -> dict:
    if config.MOCK_MODE:
        return mock_data.SCRAPE.get(co["name"], {"pages": {}, "jobs": [], "keyword_hits": {}})

    name = co["name"]
    domain = resolve_domain(name, co.get("domain"))
    if domain != co.get("domain"):
        log.info("%s: domain %s -> %s", name, co.get("domain"), domain)
    co["domain"] = domain
    data: dict = {"pages": _company_site(domain) if domain else {}, "jobs": _greenhouse_jobs(name), "third_party": {}}
    q = quote_plus(name)
    for label, url in {
        "g2": f"https://www.g2.com/search?query={q}",
        "indeed": f"https://www.indeed.com/jobs?q={q}+security+compliance",
        "wellfound": f"https://wellfound.com/company/{normalize(name)}/jobs",
    }.items():
        data["third_party"][label] = _best_effort(url) or "unavailable (blocked or not found)"
    blob = " ".join(data["pages"].values()) + " " + " ".join(data["jobs"]) + " " + \
        " ".join(v for v in data["third_party"].values() if not v.startswith("unavailable"))
    data["keyword_hits"] = _keyword_hits(blob)
    return data
