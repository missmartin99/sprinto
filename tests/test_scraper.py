"""Scraper helpers, tested on small HTML snippets (no network)."""
from lead_agent import scraper

HTML = """<html><body><header><nav>Skip to main content Solutions Pricing Login</nav></header>
<main><h1>Acme</h1><p>%s</p><a href="/trust-center">Trust Center</a>
<a href="https://jobs.lever.co/acme-co">We're hiring</a><a href="https://other.com/security">x</a></main>
<footer>Copyright junk</footer></body></html>""" % ("We help teams ship faster. " * 20)


def test_text_drops_navigation_and_footer():
    t = scraper._text(HTML)
    assert "Skip to main content" not in t and "Copyright junk" not in t and "ship faster" in t


def test_discover_links_uses_real_same_site_links_only():
    found = scraper._discover_links(HTML, "acme.com")
    assert found["trust"] == "https://acme.com/trust-center"
    assert "other.com" not in " ".join(found.values())


def test_ats_slug_detected():
    assert scraper.ATS_PATTERNS["lever"].findall(HTML) == ["acme-co"]
    assert scraper.ATS_PATTERNS["greenhouse"].findall("https://boards.greenhouse.io/acme") == ["acme"]
    assert scraper.ATS_PATTERNS["ashby"].findall("https://jobs.ashbyhq.com/acme") == ["acme"]


def test_find_jobs_prefers_linked_board(monkeypatch):
    calls = []
    monkeypatch.setattr(scraper, "_ats_jobs", lambda kind, slug: calls.append((kind, slug)) or (["Security Engineer"] if (kind, slug) == ("lever", "acme-co") else []))
    assert scraper.find_jobs("Acme", {"careers": HTML}) == ["Security Engineer"]
    assert calls[0] == ("lever", "acme-co")


def test_resolve_domain_falls_back_to_web_search(monkeypatch):
    monkeypatch.setattr(scraper, "_live_homepage", lambda d, n: "real site text" if d == "found-site.io" else None)
    monkeypatch.setattr(scraper.llm, "site_matches_company", lambda *a: True)
    monkeypatch.setattr(scraper.llm, "find_domain_web", lambda *a: "found-site.io")
    assert scraper.resolve_domain("Zork", None, "SaaS", "Series A") == "found-site.io"


def test_resolve_domain_rejects_unverified_web_answer(monkeypatch):
    monkeypatch.setattr(scraper, "_live_homepage", lambda d, n: "text" if d == "wrong.com" else None)
    monkeypatch.setattr(scraper.llm, "site_matches_company", lambda *a: False)
    monkeypatch.setattr(scraper.llm, "find_domain_web", lambda *a: "wrong.com")
    assert scraper.resolve_domain("Zork", None) is None
