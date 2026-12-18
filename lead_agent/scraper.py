"""PROCESSING: 'Scrape & collect data for the 10 shortlisted companies'.

Sources per the map: company website, G2, Indeed, Wellfound, Greenhouse.
G2 / Indeed / Wellfound actively block bots, so those are best effort: if blocked we record
that fact instead of failing. Greenhouse has a public JSON API that works well.
"""
import logging
import re
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import config, mock_data
from . import llm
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


def _text(html: str, limit: int = 3000, strip_nav: bool = True) -> str:
    """Visible text of a page. Menus, headers and footers are dropped so the limit is spent on real content."""
    soup = BeautifulSoup(html, "html.parser")
    drop = ["script", "style", "noscript", "svg", "iframe"] + (["nav", "header", "footer", "aside", "form"] if strip_nav else [])
    for t in soup(drop):
        t.decompose()
    if strip_nav:
        for t in soup.select('[role="navigation"], [class*="navbar"], [class*="menu"], [id*="menu"], [class*="cookie"]'):
            t.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    if strip_nav and len(text) < 300:  # over-stripped (layout built from <header>/<div>): fall back to everything
        return _text(html, limit, strip_nav=False)
    return text[:limit]


# Pages we look for. Keywords are matched against link text/paths found on the homepage (real links beat guessed URLs).
LINK_KEYWORDS = {"trust": ("trust", "security"), "compliance": ("compliance", "soc 2", "soc2", "iso 27001"),
                 "careers": ("careers", "jobs", "join us", "we're hiring", "work with us"),
                 "enterprise": ("enterprise",), "pricing": ("pricing",), "customers": ("customers", "case stud"),
                 "blog": ("blog", "news", "press", "updates")}
ATS_PATTERNS = {
    "greenhouse": re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", re.I),
    "lever": re.compile(r"jobs\.(?:eu\.)?lever\.co/([\w-]+)", re.I),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/([\w%.-]+)", re.I),
}


def _same_site(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain) or domain.endswith("." + host)


def _discover_links(html: str, domain: str) -> dict[str, str]:
    """Find the site's real trust / careers / etc. pages from the links on a page."""
    found: dict[str, str] = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = urljoin(f"https://{domain}/", a["href"]).split("#")[0]
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not _same_site(u.netloc.removeprefix("www."), domain):
            continue
        hay = f"{a.get_text(' ', strip=True)} {u.path} {u.netloc}".lower()
        for label, kws in LINK_KEYWORDS.items():
            if label not in found and any(k in hay for k in kws):
                found[label] = url
    return found


def _company_site(domain: str) -> tuple[dict, dict]:
    """Returns ({label: text}, {label: raw html}). Real links from the homepage first, then guessed paths."""
    pages: dict[str, str] = {}
    raw: dict[str, str] = {}
    home_html = _get(f"https://{domain}")
    if not home_html:
        return pages, raw
    raw["home"], pages["home"] = home_html, _text(home_html)
    seen = {pages["home"][:300]}

    def add(label: str, url: str):
        if label in pages:
            return
        html = _get(url)
        if not html:
            return
        text = _text(html, 4000 if label in ("trust", "security", "compliance", "careers") else 3000)
        if len(text) < 80 or text[:300] in seen:  # empty, or a single-page-app returning the homepage for any URL
            return
        seen.add(text[:300])
        raw[label], pages[label] = html, text

    for label, url in _discover_links(home_html, domain).items():
        add(label, url)
    for label, path in SITE_PATHS.items():  # fall back to guessed paths for anything not linked
        if label != "home":
            add(label, f"https://{domain}{path}")
    return pages, raw


_PARKED = ("for sale", "buy this domain", "domain is available", "domain may be for sale", "this domain", "parked",
           "make an offer", "premium domain", "domain name is for sale")


def _live_homepage(domain: str, name: str) -> str | None:
    """Homepage text if `domain` is a live site that mentions the company (not parked/for sale), else None."""
    html = _get(f"https://{domain}")
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string if soup.title and soup.title.string else ""
    text = _text(html, 6000)
    low = f"{title} {text}".lower()
    if any(p in low[:1500] for p in _PARKED) or len(text) < 200:
        return None
    return f"{title} {text}" if normalize(name) in normalize(f"{title} {text}") else None


def resolve_domain(name: str, given: str | None, sector: str | None = None, stage: str | None = None) -> str | None:
    """Find the company's real site: try the given domain, then likely guesses. Each live candidate must also
    pass a model check that it is the company described (stops e.g. Axis Communications for the Axis fintech)."""
    slug = normalize(name)
    candidates = ([given.lower().removeprefix("www.")] if given else []) + [
        f"{slug}.com", f"{slug}.io", f"{slug}.ai", f"get{slug}.com", f"{slug}hq.com", f"{slug}.co", f"use{slug}.com"]
    tried: set[str] = set()

    def check(d: str) -> bool:
        tried.add(d)
        text = _live_homepage(d, name)
        return bool(text) and (config.MOCK_MODE or llm.site_matches_company(name, sector, text))

    for d in dict.fromkeys(candidates):          # 1) the given domain, then cheap name-based guesses
        if check(d):
            return d
    found = llm.find_domain_web(name, sector, stage)   # 2) fallback: web search, verified like any other
    if found and found not in tried and check(found):
        log.info("%s: domain found by web search -> %s", name, found)
        return found
    return None


def _json(url: str):
    try:
        r = requests.get(url, headers=HEADERS, timeout=config.HTTP_TIMEOUT)
        return r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def _ats_jobs(kind: str, slug: str) -> list[str]:
    """Open job titles from a public job-board API."""
    if kind == "greenhouse":
        d = _json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
        return [j["title"] for j in (d or {}).get("jobs", [])]
    if kind == "lever":
        d = _json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        return [j["text"] for j in d] if isinstance(d, list) else []
    if kind == "ashby":
        d = _json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        return [j["title"] for j in (d or {}).get("jobs", [])]
    return []


def find_jobs(name: str, raw_pages: dict) -> list[str]:
    """Job titles: use the job board actually linked from the company's own pages; else guess slugs from the name."""
    html = " ".join(raw_pages.get(k, "") for k in ("careers", "home"))
    tried = set()
    for kind, pat in ATS_PATTERNS.items():          # 1) boards linked/embedded on their site
        for slug in dict.fromkeys(pat.findall(html)):
            if slug.lower() in ("embed", "jobs", "j", "v1"):
                continue
            tried.add((kind, slug.lower()))
            if jobs := _ats_jobs(kind, slug):
                return jobs[:120]
    for slug in dict.fromkeys([normalize(name), name.lower().replace(" ", "-")]):   # 2) guesses
        for kind in ATS_PATTERNS:
            if (kind, slug) not in tried and (jobs := _ats_jobs(kind, slug)):
                return jobs[:120]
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
    domain = resolve_domain(name, co.get("domain"), co.get("sector"), co.get("funding_stage"))
    if domain != co.get("domain"):
        log.info("%s: domain %s -> %s", name, co.get("domain"), domain)
    co["domain"] = domain
    pages, raw = _company_site(domain) if domain else ({}, {})
    data: dict = {"pages": pages, "jobs": find_jobs(name, raw) if domain else [], "third_party": {}}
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
