"""The eval suite is part of the test suite: every offline case must pass, and the harness must fail loudly."""
from evals import harness


def test_all_offline_eval_cases_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "RESULTS", tmp_path)
    rep = harness.run_all(offline=True)
    bad = [(c["id"], c["observed"]) for c in rep["cases"] if c["result"] == "fail"]
    assert not bad
    assert rep["total"] >= 60 and rep["by_severity"]["Critical"]["failed"] == 0


def test_a_crashing_case_is_a_failure_and_closes_the_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "RESULTS", tmp_path)
    from evals import cases  # noqa: F401
    harness.case("T-X", "DP", "boom", "", "", "Critical", "failure")(lambda: 1 / 0)
    try:
        rep = harness.run_all(offline=True, only="T-X")
    finally:
        harness.CASES.pop()
    assert rep["failed"] == 1 and rep["ship"] is False


def test_skipped_critical_cases_do_not_open_the_gate():
    rows = [{"severity": "Critical", "result": "skipped", "dp": "x", "partition": "failure"}]
    assert harness.summarise(rows)["ship"] is False
