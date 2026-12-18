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
    job = {"title": "Security Engineer", "text": "Own our SOC 2 programme"}
    monkeypatch.setattr(scraper, "_ats_jobs", lambda kind, slug: calls.append((kind, slug)) or ([job] if (kind, slug) == ("lever", "acme-co") else []))
    titles, signals = scraper.find_jobs("Acme", {"careers": HTML})
    assert titles == ["Security Engineer"] and calls[0] == ("lever", "acme-co")
    assert signals[0]["why"] == "description mentions SOC 2"


def test_job_signals_flags_compliance_descriptions_and_titles_only():
    jobs = [{"title": "Backend Engineer", "text": "We use postgres. Security matters to us."},
            {"title": "Backend Engineer II", "text": "You will help us achieve ISO 27001 certification."},
            {"title": "Head of Security", "text": "Lead security."},
            {"title": "Enterprise Account Executive", "text": "Sell."}]
    got = {s["title"]: s["why"] for s in scraper.job_signals(jobs)}
    assert "Backend Engineer" not in got                     # generic 'security' in a description is not a signal
    assert "ISO 27001" in got["Backend Engineer II"] and got["Head of Security"] == "title"
    assert "Enterprise Account Executive" in got


def test_external_trust_centre_link_and_vendor_detected():
    home = '<a href="https://trust.acme.ai/">Trust</a><a href="https://other.com/security">x</a>'
    urls = scraper._discover_links(home, "acme.com")
    assert urls["trust_external"] == "https://trust.acme.ai/"
    tc = scraper.detect_trust_center({"trust_external": "<script src='https://cdn.vanta.com/x.js'></script>"}, urls)
    assert tc["vendor"] == "Vanta" and tc["vendor_role"] == "rival"


def test_vendor_word_in_unrelated_page_does_not_count():
    tc = scraper.detect_trust_center({"home": "We love Vanta", "trust": "We take security seriously."}, {"trust": "https://a.com/trust"})
    assert "vendor" not in tc


def test_compliance_mentions_give_context():
    m = scraper.compliance_mentions({"trust": "We completed our SOC 2 Type II audit in 2025.", "home": "hello"})
    assert m[0]["term"] == "SOC 2" and "Type II" in m[0]["snippet"]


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
