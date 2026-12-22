"""Pipeline tests in MOCK_MODE: offline, no API keys, temp database."""
import pytest

from lead_agent import config, db, llm, pipeline


@pytest.fixture(autouse=True)
def mock_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODE", True)
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))


def test_run_returns_only_icp_fit_with_poc():
    records = pipeline.run_daily()
    assert records, "mock run should produce ICP-fit companies"
    for r in records:
        assert r["icp_fit"] == 1
        assert r["poc_email"]
        assert r["status"] == "new"


def test_non_fit_companies_are_stored_but_not_in_daily_record():
    pipeline.run_daily()
    all_rows = db.daily_records(icp_only=False)
    fit_rows = db.daily_records(icp_only=True)
    assert len(all_rows) > len(fit_rows)


def test_rerun_same_day_does_not_duplicate():
    first = pipeline.run_daily()
    second = pipeline.run_daily()
    assert len(first) == len(second)
    assert len(db.daily_records(icp_only=False)) == len(
        {(r["run_date"], r["company_id"]) for r in db.daily_records(icp_only=False)}
    )


def test_real_mode_skips_known_companies(monkeypatch):
    pipeline.run_daily()
    monkeypatch.setattr(config, "MOCK_MODE", False)
    monkeypatch.setattr(pipeline.sources, "fetch_articles", lambda *a: [])
    monkeypatch.setattr(
        pipeline.llm, "shortlist_companies",
        lambda arts: [{"name": "Acme Vault", "domain": "acmevault.example"}],
    )
    pipeline.run_daily()  # would raise on scrape/LLM if Acme Vault were not skipped


def test_update_status():
    records = pipeline.run_daily()
    db.update_status(records[0]["id"], "contacted")
    updated = db.daily_records()
    assert any(r["id"] == records[0]["id"] and r["status"] == "contacted" for r in updated)


def test_normalize_collapses_variants():
    assert llm.normalize("Acme Vault, Inc.") == llm.normalize("acme vault")


# ---- contact selection (no network: Hunter and web search are replaced with fakes) ----
from lead_agent import hunter  # noqa: E402


def _hunter(monkeypatch, people):
    monkeypatch.setattr(hunter, "_fetch", lambda d: people)


def _web(monkeypatch, people):
    monkeypatch.setattr(hunter.llm, "find_stakeholders_web", lambda *a: people)


def _h(email, position, conf=80):
    return {"value": email, "position": position, "first_name": email[0].upper(), "last_name": "X", "confidence": conf}


def test_classify_priority_and_whole_words():
    assert hunter.classify("Head of Security")[0] == 1
    assert hunter.classify("Governance, Risk & Compliance Manager")[0] == 1
    assert hunter.classify("VP of Engineering")[0] == 2
    assert hunter.classify("Head of Infrastructure")[0] == 2
    assert hunter.classify("Chief Technology Officer")[0] == 3
    assert hunter.classify("CEO & Co-founder")[0] == 4
    assert hunter.classify("VP of Alliances") is None and hunter.classify("Director of Marketing") is None
    assert hunter.classify("Director of Marketing") is None      # 'cto' inside 'Director' must not match


def test_web_search_finds_compliance_person_when_hunter_has_only_ceo(monkeypatch):
    _hunter(monkeypatch, [_h("ceo@x.com", "CEO")])
    _web(monkeypatch, [{"name": "Dana Lee", "title": "Head of Compliance", "source_url": "https://x.com/team"}])
    poc = hunter.find_poc("x.com", "X")
    assert poc["role"] == "Head of Compliance" and poc["email"] is None
    assert poc["tier"].startswith("Compliance") and "https://x.com/team" in poc["source"]


def test_hunter_compliance_contact_wins_and_skips_web_search(monkeypatch):
    _hunter(monkeypatch, [_h("s@x.com", "Head of Security"), _h("c@x.com", "CEO")])
    monkeypatch.setattr(hunter.llm, "find_stakeholders_web", lambda *a: (_ for _ in ()).throw(AssertionError("no web search needed")))
    assert hunter.find_poc("x.com", "X")["email"] == "s@x.com"


def test_relevant_vp_beats_cto_and_ceo_is_last_resort(monkeypatch):
    _hunter(monkeypatch, [_h("cto@x.com", "CTO"), _h("vp@x.com", "VP Engineering"), _h("ceo@x.com", "CEO")])
    _web(monkeypatch, [])
    assert hunter.find_poc("x.com", "X")["email"] == "vp@x.com"
    _hunter(monkeypatch, [_h("ceo@x.com", "CEO"), _h("m@x.com", "Director of Marketing")])
    assert hunter.find_poc("x.com", "X")["email"] == "ceo@x.com"


def test_no_target_titles_means_no_contact(monkeypatch):
    _hunter(monkeypatch, [_h("a@x.com", "Account Executive"), _h("m@x.com", "VP of Alliances")])
    _web(monkeypatch, [])
    assert hunter.find_poc("x.com", "X") is None


def test_hunter_disabled_makes_no_network_call(monkeypatch):
    import requests
    monkeypatch.setattr(config, "MOCK_MODE", False)
    monkeypatch.setattr(config, "HUNTER_ENABLED", False)
    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network call!")))
    assert hunter._fetch("x.com") == []


def test_c_level_leaders_count_and_engineering_beats_sales(monkeypatch):
    assert hunter.classify("Chief Operating Officer")[0] == 2 and hunter.classify("Chief Revenue Officer")[0] == 2
    assert hunter.classify("Chief Marketing Officer") is None and hunter.classify("Chief Financial Officer") is None
    _hunter(monkeypatch, [_h("s@x.com", "Head of Sales"), _h("e@x.com", "VP Engineering"), _h("o@x.com", "Chief Operating Officer")])
    _web(monkeypatch, [])
    assert hunter.find_poc("x.com", "X")["email"] == "e@x.com"
