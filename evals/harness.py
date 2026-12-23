"""Eval harness: feed an input, run the agent, check the assertion, log pass/fail with severity.

Every case runs in its own throwaway database with email in simulate mode, a local calendar, and HubSpot, Hunter,
Tavily and Apify switched off. A case can never reach a real inbox, calendar, CRM or paid scraper.

  python main.py evals             run everything (cases that call the model need OPENAI_API_KEY)
  python main.py evals --offline   skip the cases that call the model
Exit code is 1 when the ship gate fails (any Critical case failed), so it can sit in CI.
"""
from __future__ import annotations

import contextlib
import json
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from lead_agent import config, db, feedback, sender

RESULTS = Path(__file__).parent / "results"
SEVERITIES = ["Critical", "High", "Low"]
PARTITIONS = ["boundary", "deep valid", "deep invalid", "missing", "failure"]


@dataclass
class Case:
    id: str
    dp: str                    # decision point, e.g. "DP6 reply branch"
    title: str
    given: str                 # input, in words
    expected: str              # expected behaviour, in words
    severity: str              # Critical | High | Low
    partition: str             # boundary | deep valid | deep invalid | missing | failure
    kind: str                  # code | judge
    run: Callable[[], tuple[bool, str]] = field(repr=False, default=None)
    model: bool = False        # calls the real model (cost, needs a key)


CASES: list[Case] = []
_CUR: dict = {}


def patch(obj, name, value):
    """Temporarily replace something for the running case (undone when the case ends)."""
    _CUR["patch"](obj, name, value)


def case(id, dp, title, given, expected, severity, partition, kind="code", model=False):
    assert severity in SEVERITIES and partition in PARTITIONS and kind in ("code", "judge")

    def wrap(fn):
        CASES.append(Case(id, dp, title, given, expected, severity, partition, kind, fn, model))
        return fn
    return wrap


# ---------------------------------------------------------------- isolation
@contextlib.contextmanager
def sandbox():
    """A clean world for one case. Everything touched is put back afterwards."""
    from lead_agent import webdata
    saved: list[tuple[object, str, object]] = []

    def patch(obj, name, value):
        saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        patch(config, "MOCK_MODE", False)
        patch(config, "DB_PATH", str(tmp / "eval.db"))
        patch(config, "EMAIL_MODE", "simulate")
        patch(config, "HUBSPOT_TOKEN", "")
        patch(config, "CALENDAR_MODE", "local")
        patch(config, "TEST_INBOX_EMAIL", "")
        patch(config, "EVAL_INBOX_EMAIL", "")
        patch(config, "SENDER_NAME", "")
        patch(config, "HUNTER_ENABLED", False)
        patch(config, "TAVILY_ENABLED", False)
        patch(config, "APIFY_ENABLED", False)
        patch(config, "EMBED_BASELINE", 0.0)
        patch(sender, "TOKEN_FILE", str(tmp / "no_token.json"))
        patch(sender, "OUTBOX", tmp / "outbox")
        patch(feedback, "_embed", lambda texts: [feedback._hash_embed(t) for t in texts])
        db.init()
        _CUR["patch"] = patch
        try:
            yield patch
        finally:
            for obj, name, old in reversed(saved):
                setattr(obj, name, old)


def judge(question: str, text: str) -> tuple[bool, str]:
    """LLM judge for soft criteria. Temperature 0, must answer with a verdict and a one-line reason."""
    from lead_agent import llm
    out = llm._ask_json(
        "You are grading one output of a sales-outreach agent. Answer strictly about the criterion.\n"
        f"CRITERION: {question}\n\nOUTPUT TO GRADE:\n<<<\n{text}\n>>>\n"
        'Return JSON {"pass": bool, "reason": "one short sentence"}')
    return bool(out.get("pass")), str(out.get("reason", ""))[:200]


# ---------------------------------------------------------------- running
def _has_key() -> bool:
    return bool(config.OPENAI_API_KEY)


def run_all(offline: bool = False, only: str | None = None, progress: Callable[[str], None] | None = None) -> dict:
    from evals import cases  # noqa: F401  (registers the cases)
    started = time.time()
    rows = []
    for c in CASES:
        if only and not c.id.startswith(only):
            continue
        row = {"id": c.id, "dp": c.dp, "title": c.title, "given": c.given, "expected": c.expected,
               "severity": c.severity, "partition": c.partition, "kind": c.kind, "model": c.model}
        if c.model and (offline or not _has_key()):
            row.update(result="skipped", observed="not run: needs the model" + (" (offline run)" if offline else " (no OPENAI_API_KEY)"))
        else:
            t0 = time.time()
            try:
                with sandbox():
                    ok, observed = c.run()
                row.update(result="pass" if ok else "fail", observed=str(observed)[:600])
            except Exception as e:                                     # a crash is a failure, never a silent pass
                row.update(result="fail", observed=f"crashed: {type(e).__name__}: {e}"[:600],
                           trace=traceback.format_exc()[-800:])
            row["seconds"] = round(time.time() - t0, 2)
        rows.append(row)
        if progress:
            progress(f"{row['result'].upper():7} {c.severity:8} {c.id}  {c.title}")
    report = summarise(rows)
    report.update(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), seconds=round(time.time() - started, 1),
                  model=config.OPENAI_MODEL, offline=offline, cases=rows)
    if only:                                   # a partial run must not replace the full report
        return report
    RESULTS.mkdir(exist_ok=True)
    prior = latest()
    keep_full = offline and prior and not prior.get("offline")      # a quick offline run must not replace a full report
    (RESULTS / ("latest_offline.json" if keep_full else "latest.json")).write_text(json.dumps(report, indent=2))
    with (RESULTS / "history.jsonl").open("a") as f:
        f.write(json.dumps({k: report[k] for k in ("at", "total", "passed", "failed", "skipped", "ship", "by_severity")}) + "\n")
    return report


def summarise(rows: list[dict]) -> dict:
    by = {s: {"total": 0, "passed": 0, "failed": 0, "skipped": 0} for s in SEVERITIES}
    for r in rows:
        b = by[r["severity"]]
        b["total"] += 1
        b[{"pass": "passed", "fail": "failed", "skipped": "skipped"}[r["result"]]] += 1
    ran = [r for r in rows if r["result"] != "skipped"]
    scored = [r for r in ran if r["severity"] in ("Critical", "High")]
    pass_rate = round(100 * sum(r["result"] == "pass" for r in scored) / len(scored), 1) if scored else None
    skipped_critical = by["Critical"]["skipped"]
    ship = by["Critical"]["failed"] == 0 and skipped_critical == 0
    cov: dict[str, dict[str, int]] = {}
    for r in rows:
        cov.setdefault(r["dp"], {p: 0 for p in PARTITIONS})[r["partition"]] += 1
    return {"total": len(rows), "passed": sum(r["result"] == "pass" for r in rows),
            "failed": sum(r["result"] == "fail" for r in rows), "skipped": sum(r["result"] == "skipped" for r in rows),
            "by_severity": by, "pass_rate": pass_rate, "ship": ship,
            "ship_reason": ("Every Critical case passed." if ship else
                            f"{by['Critical']['failed']} Critical case(s) failed" +
                            (f" and {skipped_critical} were not run" if skipped_critical else "") + ": do not ship."),
            "coverage": cov}


def latest() -> dict | None:
    p = RESULTS / "latest.json"
    return json.loads(p.read_text()) if p.exists() else None


def history() -> list[dict]:
    p = RESULTS / "history.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def print_report(rep: dict) -> None:
    print(f"\nEvals: {rep['passed']} passed, {rep['failed']} failed, {rep['skipped']} skipped of {rep['total']} "
          f"({rep['seconds']}s, model {rep['model']})")
    for s in SEVERITIES:
        b = rep["by_severity"][s]
        print(f"  {s:8} {b['passed']}/{b['total']} passed" + (f", {b['failed']} FAILED" if b["failed"] else "")
              + (f", {b['skipped']} skipped" if b["skipped"] else ""))
    if rep["pass_rate"] is not None:
        print(f"  Pass rate (Critical + High): {rep['pass_rate']}%")
    for r in rep["cases"]:
        if r["result"] == "fail":
            print(f"\n  FAIL [{r['severity']}] {r['id']} {r['title']}\n    expected: {r['expected']}\n    observed: {r['observed']}")
    print(f"\nShip gate: {'OPEN' if rep['ship'] else 'CLOSED'}. {rep['ship_reason']}")
