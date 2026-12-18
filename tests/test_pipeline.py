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
    monkeypatch.setattr(pipeline.sources, "fetch_articles", lambda: [])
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


def test_poc_title_matching_uses_whole_words(monkeypatch):
    from lead_agent import hunter
    monkeypatch.setattr(hunter, "_fetch", lambda d: [
        {"value": "m@x.com", "position": "Director of Marketing", "first_name": "M", "last_name": "D", "confidence": 99},
        {"value": "c@x.com", "position": "CEO", "first_name": "C", "last_name": "E", "confidence": 80}])
    poc = hunter.find_poc("x.com")
    assert poc["email"] == "c@x.com" and poc["tier"] == "CEO"


def test_poc_falls_back_to_most_senior_contact(monkeypatch):
    from lead_agent import hunter
    monkeypatch.setattr(hunter, "_fetch", lambda d: [
        {"value": "a@x.com", "position": "Director of Sales", "confidence": 99},
        {"value": "b@x.com", "position": "Chief Revenue Officer", "confidence": 70},
        {"value": "c@x.com", "position": "Account Executive", "confidence": 95}])
    poc = hunter.find_poc("x.com")
    assert poc["email"] == "b@x.com" and poc["tier"] == hunter.FALLBACK_TIER
    monkeypatch.setattr(hunter, "_fetch", lambda d: [{"value": "c@x.com", "position": "Account Executive"}])
    assert hunter.find_poc("x.com") is None
