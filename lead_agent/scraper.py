"""PROCESSING: 'Scrape & collect data for the 10 shortlisted companies'.

Per company we collect:
  - pages: homepage + trust/security/compliance/careers/... (real links first, guessed paths as fallback), fetched in parallel
  - trust_center: where their trust centre lives and which vendor runs it (Vanta, Drata, ... = rival -> "parked")
  - compliance_mentions: short snippets where SOC 2 / ISO 27001 / HIPAA / GDPR are mentioned
  - jobs / job_signals: open roles from Greenhouse, Lever or Ashby, and the ones that mention compliance work
  - third_party: G2 / Indeed / Wellfound (best effort; they mostly block bots)
"""
import html as htmllib
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import config, llm, mock_data, webdata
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


# ---------------------------------------------------------------- link discovery
# Keywords are matched against link text/paths found on the homepage (real links beat guessed URLs).
LINK_KEYWORDS = {"trust": ("trust", "security"), "compliance": ("compliance", "soc 2", "soc2", "iso 27001"),
                 "careers": ("careers", "jobs", "join us", "we're hiring", "work with us"),
                 "enterprise": ("enterprise",), "pricing": ("pricing",), "customers": ("customers", "case stud"),
                 "blog": ("blog", "news", "press", "updates")}
ATS_PATTERNS = {
    "greenhouse": re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", re.I),
    "lever": re.compile(r"jobs\.(?:eu\.)?lever\.co/([\w-]+)", re.I),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/([\w%.-]+)", re.I),
}
# Trust centres are often hosted off the company's own domain (trust.company.ai, or a compliance vendor's host).
TRUST_SUBDOMAINS = ("trust.", "security.", "trustcenter.", "trust-center.")
TRUST_VENDOR_HOSTS = ("vanta.com", "drata.com", "secureframe.com", "thoropass.com", "safebase.io", "whistic.com",
                      "conveyor.com", "trustcloud.ai", "scrut.io", "hyperproof.io", "sprinto.com")

# vendor -> (regex, role). "rival" = sells compliance automation, so the company has already solved this -> parked.
TRUST_VENDORS = {
    "Vanta": (r"\bvanta\b", "rival"), "Drata": (r"\bdrata\b", "rival"), "Secureframe": (r"\bsecureframe\b", "rival"),
    "Thoropass": (r"\bthoropass\b|\blaika\b", "rival"), "Scrut": (r"\bscrut\.io\b|\bscrut automation\b", "rival"),
    "Hyperproof": (r"\bhyperproof\b", "rival"), "Anecdotes": (r"\banecdotes\.ai\b", "rival"),
    "TrustCloud": (r"\btrustcloud\b", "rival"), "Sprinto": (r"\bsprinto\b", "customer"),
    "SafeBase": (r"\bsafebase\b", "platform"), "Whistic": (r"\bwhistic\b", "platform"), "Conveyor": (r"\bconveyor\.com\b", "platform"),
}
COMPLIANCE_TERMS = {"SOC 2": r"soc ?2", "ISO 27001": r"iso ?27001", "HIPAA": r"hipaa", "GDPR": r"gdpr", "PCI DSS": r"pci[- ]?dss"}
STRONG_JOB_TERMS = re.compile(r"soc ?2|iso ?27001|\bgrc\b|hipaa|pci[- ]?dss|security questionnaire", re.I)
JOB_TITLE_TERMS = re.compile(r"secur|complian|\bgrc\b|\brisk\b|\bprivacy\b|\bciso\b|enterprise (account|sales)|\bsoc\b", re.I)


def _same_site(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain) or domain.endswith("." + host)


def _discover_links(html: str, domain: str) -> dict[str, str]:
    """Find the site's real trust / careers / etc. pages from the links on a page (incl. off-domain trust centres)."""
    found: dict[str, str] = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = urljoin(f"https://{domain}/", a["href"]).split("#")[0]
        u = urlparse(url)
        host = u.netloc.lower().removeprefix("www.")
        if u.scheme not in ("http", "https"):
            continue
        if not _same_site(host, domain):
            if host.startswith(TRUST_SUBDOMAINS) or any(host == v or host.endswith("." + v) for v in TRUST_VENDOR_HOSTS):
                found.setdefault("trust_external", url)
            continue
        hay = f"{a.get_text(' ', strip=True)} {u.path} {u.netloc}".lower()
        for label, kws in LINK_KEYWORDS.items():
            if label not in found and any(k in hay for k in kws):
                found[label] = url
    return found


def detect_trust_center(raw: dict, urls: dict[str, str]) -> dict:
    """Where the trust centre lives and which vendor runs it, from trust-related pages' HTML and links."""
    keys = ("trust", "security", "trust_center", "trust_external")
    trust_urls = {k: v for k, v in urls.items() if k in keys}
    if not trust_urls and not any(k in raw for k in keys):
        return {}
    haystack = " ".join([raw.get(k, "") for k in keys] + list(trust_urls.values())).lower()
    out = {"url": trust_urls.get("trust_external") or trust_urls.get("trust") or trust_urls.get("trust_center")
           or trust_urls.get("security")}
    for vendor, (pattern, role) in TRUST_VENDORS.items():
        if re.search(pattern, haystack):
            out.update(vendor=vendor, vendor_role=role)
            break
    return out


def compliance_mentions(pages: dict) -> list[dict]:
    """Short snippets around SOC 2 / ISO 27001 / ... mentions (trust pages first), so the model sees them in context."""
    order = ["trust", "security", "trust_center", "trust_external", "compliance", "enterprise", "pricing", "home",
             "customers", "blog", "news"]
    out = []
    for term, pat in COMPLIANCE_TERMS.items():
        n = 0
        for label in order + [k for k in pages if k not in order]:
            m = re.search(pat, pages.get(label, ""), re.I)
            if m:
                s = pages[label]
                out.append({"term": term, "page": label, "snippet": s[max(0, m.start() - 90): m.end() + 90]})
                n += 1
            if n >= 2:
                break
    return out[:12]


# ---------------------------------------------------------------- fetching the site (in parallel)
def _company_site(domain: str) -> tuple[dict, dict, dict]:
    """Returns (page texts, raw html, discovered urls). All candidate pages are fetched in parallel."""
    home_html = _get(f"https://{domain}")
    if not home_html:
        return {}, {}, {}
    found = _discover_links(home_html, domain)
    plan: dict[str, str] = dict(found)                       # real links first ...
    for label, path in SITE_PATHS.items():                   # ... then guessed paths for anything not linked
        if label != "home":
            plan.setdefault(label, f"https://{domain}{path}")
    with ThreadPoolExecutor(max_workers=8) as ex:
        fetched = dict(zip(plan, ex.map(_get, plan.values())))

    pages = {"home": _text(home_html)}
    raw = {"home": home_html}
    seen = {pages["home"][:300]}
    for label, html in fetched.items():
        if not html:
            continue
        text = _text(html, 4000 if label in ("trust", "security", "compliance", "careers", "trust_external") else 3000)
        if label == "trust_external":
            raw[label] = html            # trust centres are often JavaScript apps: keep HTML even with little text
        if len(text) < 80 or text[:300] in seen:   # empty, or a single-page-app returning the homepage for any URL
            continue
        seen.add(text[:300])
        raw[label], pages[label] = html, text
    return pages, raw, found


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


# ---------------------------------------------------------------- jobs
def _json(url: str):
    try:
        r = requests.get(url, headers=HEADERS, timeout=config.HTTP_TIMEOUT)
        return r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(htmllib.unescape(html or ""), "html.parser").get_text(" ")).strip()


def _ats_jobs(kind: str, slug: str) -> list[dict]:
    """Open jobs [{title, text}] from a public job-board API (text = the full description)."""
    if kind == "greenhouse":
        d = _json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
        return [{"title": j["title"], "text": _plain(j.get("content", ""))} for j in (d or {}).get("jobs", [])]
    if kind == "lever":
        d = _json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        return [{"title": j["text"], "text": " ".join([j.get("descriptionPlain", ""), j.get("additionalPlain", "")] +
                                                      [_plain(x.get("content", "")) for x in j.get("lists", [])])}
                for j in d] if isinstance(d, list) else []
    if kind == "ashby":
        d = _json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        return [{"title": j["title"], "text": j.get("descriptionPlain", "")} for j in (d or {}).get("jobs", [])]
    return []


def job_signals(jobs: list[dict]) -> list[dict]:
    """Jobs that matter: a description naming SOC 2 / ISO 27001 / GRC..., or a security/compliance/enterprise-sales title."""
    out = []
    for j in jobs:
        strong = STRONG_JOB_TERMS.search(j["text"])
        if strong or JOB_TITLE_TERMS.search(j["title"]):
            out.append({"title": j["title"],
                        "why": f"description mentions {strong.group(0).upper()}" if strong else "title",
                        "snippet": j["text"][max(0, strong.start() - 80): strong.end() + 80] if strong else ""})
    return out[:15]


def find_jobs(name: str, raw_pages: dict) -> tuple[list[str], list[dict]]:
    """(titles, signals). Uses the job board linked from the company's own pages; else guesses slugs from the name."""
    html = " ".join(raw_pages.get(k, "") for k in ("careers", "home"))
    tried = set()
    jobs: list[dict] = []
    for kind, pat in ATS_PATTERNS.items():          # 1) boards linked/embedded on their site
        for slug in dict.fromkeys(pat.findall(html)):
            if slug.lower() in ("embed", "jobs", "j", "v1"):
                continue
            tried.add((kind, slug.lower()))
            if jobs := _ats_jobs(kind, slug):
                break
        if jobs:
            break
    if not jobs:
        for slug in dict.fromkeys([normalize(name), name.lower().replace(" ", "-")]):   # 2) guesses
            for kind in ATS_PATTERNS:
                if (kind, slug) not in tried and (jobs := _ats_jobs(kind, slug)):
                    break
            if jobs:
                break
    jobs = jobs[:150]
    return [j["title"] for j in jobs], job_signals(jobs)


# ---------------------------------------------------------------- third party + assembly
def _best_effort(url: str) -> str | None:
    html = _get(url)
    return _text(html, 1500) if html else None


def _keyword_hits(blob: str) -> dict:
    blob = blob.lower()
    return {sig: sum(blob.count(k) for k in kws) for sig, kws in config.SIGNAL_KEYWORDS.items()}


def _thin(pages: dict) -> bool:
    return sum(len(v) for v in pages.values()) < 600


def _rescue_thin_site(domain: str, pages: dict) -> dict:
    """Our plain fetch got (almost) nothing, usually a JavaScript site. Try Tavily's page reader, then an Apify browser crawl."""
    text = webdata.tavily_extract(f"https://{domain}")
    if text and len(text) >= 200:
        return {**pages, "home": text[:3000]}
    crawled = webdata.apify_crawl(f"https://{domain}")
    out = dict(pages)
    for url, txt in crawled.items():
        out.setdefault(webdata.label_for(url), txt[:3000])
    return out


def _web_evidence(name: str, domain: str | None) -> dict:
    """Tavily search in place of G2/Indeed/Wellfound, which block bots. Without a verified domain we search nothing:
    a result must contain the company's domain, because names like "Bites" or "Copley" match unrelated articles."""
    if not domain:
        return {k: "unavailable (blocked or not found)" for k in ("web_compliance", "web_hiring")}
    queries = {"web_compliance": f'"{name}" {domain} SOC 2 OR ISO 27001 OR security compliance',
               "web_hiring": f'"{name}" {domain} hiring security compliance engineer OR GRC'}
    out = {}
    for label, q in queries.items():
        hits = webdata.tavily_search(q, must_mention=domain)
        out[label] = " | ".join(f"{h['title']}: {h['content']} ({h['url']})" for h in hits)[:1500] or \
            "unavailable (blocked or not found)"
    return out


def scrape_company(co: dict) -> dict:
    if config.MOCK_MODE:
        return mock_data.SCRAPE.get(co["name"], {"pages": {}, "jobs": [], "keyword_hits": {}})

    name = co["name"]
    domain = resolve_domain(name, co.get("domain"), co.get("sector"), co.get("funding_stage"))
    if domain != co.get("domain"):
        log.info("%s: domain %s -> %s", name, co.get("domain"), domain)
    co["domain"] = domain
    pages, raw, urls = _company_site(domain) if domain else ({}, {}, {})
    if domain and _thin(pages) and (webdata.tavily_on() or webdata.apify_on()):
        log.info("%s: site text is thin, trying Tavily/Apify", name)
        pages = _rescue_thin_site(domain, pages)
    titles, signals = find_jobs(name, raw) if domain else ([], [])
    data: dict = {"trust_center": detect_trust_center(raw, urls), "compliance_mentions": compliance_mentions(pages),
                  "job_signals": signals, "jobs": titles, "pages": pages, "third_party": {}}
    if data["trust_center"].get("vendor"):
        log.info("%s: trust centre vendor %s (%s)", name, data["trust_center"]["vendor"], data["trust_center"]["vendor_role"])
    q = quote_plus(name)
    if webdata.tavily_on():
        data["third_party"] = _web_evidence(name, domain)
    for label, url in {} if webdata.tavily_on() else {
        "g2": f"https://www.g2.com/search?query={q}",
        "indeed": f"https://www.indeed.com/jobs?q={q}+security+compliance",
        "wellfound": f"https://wellfound.com/company/{normalize(name)}/jobs",
    }.items():
        data["third_party"][label] = _best_effort(url) or "unavailable (blocked or not found)"
    blob = " ".join(data["pages"].values()) + " " + " ".join(data["jobs"]) + " " + \
        " ".join(v for v in data["third_party"].values() if not v.startswith("unavailable"))
    data["keyword_hits"] = _keyword_hits(blob)
    return data
