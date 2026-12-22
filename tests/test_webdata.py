"""Tavily / Apify helpers: off by default, capped, never call the network in tests."""
import pytest

from lead_agent import config, db, scraper, webdata


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "MOCK_MODE", False)
    for k, v in dict(TAVILY_ENABLED=False, TAVILY_API_KEY="", APIFY_ENABLED=False, APIFY_TOKEN="").items():
        monkeypatch.setattr(config, k, v)     # a real .env must never make tests call the network
    db.init()
    webdata.reset_run()
    calls = []
    monkeypatch.setattr(webdata.requests, "post", lambda *a, **k: calls.append((a, k)) or Resp({"results": []}))
    return calls


def enable(monkeypatch, **kw):
    for k, v in dict(TAVILY_ENABLED=True, TAVILY_API_KEY="k", APIFY_ENABLED=True, APIFY_TOKEN="t", **kw).items():
        monkeypatch.setattr(config, k, v)


def test_off_by_default_makes_no_calls(env):
    assert webdata.tavily_search("x") == [] and webdata.tavily_extract("https://a.com") is None
    assert webdata.apify_crawl("https://a.com") == {} and env == []


def test_search_keeps_only_results_with_the_company_domain(monkeypatch):
    enable(monkeypatch)
    hits = [{"title": "Acme gets SOC 2", "url": "https://acme.com/security", "content": "passed"},
            {"title": "Who to hire before the Act Bites", "url": "https://blog.example/x", "content": "Bites hiring GRC"}]
    monkeypatch.setattr(webdata.requests, "post", lambda *a, **k: Resp({"results": hits}))
    assert [h["url"] for h in webdata.tavily_search("q", must_mention="acme.com")] == ["https://acme.com/security"]


def test_run_cap_and_month_cap(monkeypatch, env):
    enable(monkeypatch, TAVILY_RUN_CAP=2, TAVILY_MONTH_CAP=3)
    for _ in range(5):
        webdata.tavily_search("q")
    assert len(env) == 2
    webdata.reset_run()
    for _ in range(5):
        webdata.tavily_search("q")
    assert len(env) == 3 and webdata.usage()["tavily"] == 3


def test_http_error_returns_nothing(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(webdata.requests, "post", lambda *a, **k: Resp({}, 401))
    assert webdata.tavily_search("q") == [] and webdata.tavily_extract("https://a.com") is None


def test_apify_crawl_maps_pages(monkeypatch):
    enable(monkeypatch)
    items = [{"url": "https://a.com/security", "text": "SOC 2 info"}, {"url": "https://a.com/", "text": "hello"}]
    monkeypatch.setattr(webdata.requests, "post", lambda *a, **k: Resp(items))
    out = webdata.apify_crawl("https://a.com")
    assert {webdata.label_for(u) for u in out} == {"security", "home"}


def test_thin_site_rescued_by_tavily_then_apify(monkeypatch):
    monkeypatch.setattr(webdata, "tavily_extract", lambda u: "x" * 300)
    assert scraper._rescue_thin_site("a.com", {})["home"] == "x" * 300
    monkeypatch.setattr(webdata, "tavily_extract", lambda u: None)
    monkeypatch.setattr(webdata, "apify_crawl", lambda u: {"https://a.com/trust": "Trust page text"})
    assert scraper._rescue_thin_site("a.com", {"home": "hi"})["trust"] == "Trust page text"


def test_web_evidence_replaces_blocked_sites(monkeypatch):
    monkeypatch.setattr(webdata, "tavily_search", lambda q, must_mention=None: [{"title": "T", "content": "C", "url": "u"}] if "SOC" in q else [])
    ev = scraper._web_evidence("Acme", "acme.com")
    assert "T: C (u)" in ev["web_compliance"] and ev["web_hiring"].startswith("unavailable")
    assert scraper._web_evidence("Acme", None)["web_compliance"].startswith("unavailable")
