"""Stage 2 logic: decisions are computed in code, missing data is not scored, storage stays valid JSON."""
import json

from lead_agent import config, db, llm


def _out(fit=(15, 10, 5), need=(25, 20, 15, 10), gates_ok=True, **extra):
    sig = lambda p: {"points": p, "quote": "q", "source": "s"}
    names_f = ["sells_to_larger_companies", "sensitive_data", "cloud_based"]
    names_n = ["compliance_gap", "hiring", "moving_upmarket", "recent_funding"]
    return {"gates": {"g": {"pass": gates_ok, "evidence": "e"}},
            "fit": dict(zip(names_f, map(sig, fit))), "need": dict(zip(names_n, map(sig, need))),
            "decision": "borderline", "decision_reason": "r", **extra}   # model's label is deliberately wrong


def test_70_points_is_qualify_even_if_model_says_borderline():
    r = llm._flatten(_out(fit=(15, 10, 5), need=(15, 0, 15, 10)))   # 30 + 40 = 70
    assert r["score"] == 70 and r["decision"] == "qualify"


def test_thresholds():
    def decide(total_fit, total_need):
        return llm._flatten(_out(fit=(total_fit, 0, 0), need=(total_need, 0, 0, 0)))["decision"]
    assert decide(15, 29) == "skip"        # 44
    assert decide(15, 25) == "skip"        # 40
    assert llm._flatten(_out(fit=(15, 10, 5), need=(15, 0, 0, 0)))["decision"] == "borderline"  # 45
    assert llm._flatten(_out(fit=(15, 10, 5), need=(25, 0, 9, 0)))["decision"] == "borderline"  # 64
    assert llm._flatten(_out(fit=(15, 10, 5), need=(25, 0, 10, 0)))["decision"] == "qualify"    # 65


def test_failed_gate_and_parked_override_score():
    assert llm._flatten(_out(gates_ok=False))["decision"] == "skip"
    assert llm._flatten(_out(parked=True, parked_reason="has both"))["decision"] == "parked"


def test_points_are_capped():
    r = llm._flatten(_out(fit=(99, 99, 99), need=(99, 99, 99, 99)))
    assert r["score"] == 100


def test_no_website_data_is_no_data_not_skip(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODE", False)
    monkeypatch.setattr(llm, "_ask_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("model must not be called")))
    r = llm.evaluate_icp({"name": "X"}, {"pages": {}, "jobs": []})
    assert r["decision"] == "no_data" and r["icp_fit"] is False


def test_compact_keeps_valid_json():
    big = {"pages": {f"p{i}": "x" * 3000 for i in range(12)}, "jobs": [], "third_party": {"g2": "y" * 5000}}
    out = db._compact(big)
    assert len(out) <= 20000 and json.loads(out)["pages"]["p0"]


def test_scraped_block_fits_budget_and_keeps_jobs_and_trust():
    scraped = {"trust_center": {"vendor": "Vanta"}, "jobs": ["Security Engineer"], "job_signals": [{"title": "x"}],
               "pages": {f"p{i}": "z" * 4000 for i in range(15)}, "third_party": {"g2": "unavailable"}}
    out = llm.build_scraped_block(scraped, budget=24000)
    assert len(out) <= 24000
    d = json.loads(out)                                   # valid JSON, never cut mid-structure
    assert d["jobs"] == ["Security Engineer"] and d["trust_center"]["vendor"] == "Vanta"


def test_rival_trust_centre_parks_a_qualified_lead():
    v = {"decision": "qualify", "icp_fit": True, "reasons": ["great fit"]}
    out = llm.apply_parking(v, {"trust_center": {"vendor": "Vanta", "vendor_role": "rival"}})
    assert out["decision"] == "parked" and out["icp_fit"] is False and "Vanta" in out["reasons"][0]
    v2 = {"decision": "qualify", "icp_fit": True, "reasons": []}
    assert llm.apply_parking(v2, {"trust_center": {"vendor": "SafeBase", "vendor_role": "platform"}})["decision"] == "qualify"
