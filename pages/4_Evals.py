"""Evals: does the agent do what it must, and never do what it must not? Rerunnable, with a ship gate."""
import html

import pandas as pd
import streamlit as st

import ui
from evals import harness
from lead_agent import config, db

st.set_page_config(page_title="Evals", page_icon="●", layout="wide")
db.init()
ui.shell()
e = html.escape

ui.header("Evals", "A test case is an input, an expected behaviour, an assertion and a severity. One failed Critical case means we do not ship.")

c1, c2, c3 = st.columns([1, 1, 3], vertical_alignment="center")
run_offline = c1.button("Run offline (free)", help="Every case that does not call the model. A few seconds.")
run_full = c2.button("Run everything", type="primary", disabled=not config.OPENAI_API_KEY,
                     help="Also runs the cases that call the model: about 45 seconds and a few cents of OpenAI usage.")
c3.caption("Cases run in a throwaway database with email simulated, a local calendar and HubSpot, Hunter, Tavily and Apify switched off. "
           "Nothing can reach a real inbox.")
if run_offline or run_full:
    with st.spinner("Running the cases..."):
        harness.run_all(offline=run_offline)
    st.rerun()

rep = harness.latest()
if not rep:
    st.info("No run yet. Press a button above, or run `python main.py evals` in the terminal.")
    st.stop()

# ---------------------------------------------------------------- ship gate
gate = "OPEN" if rep["ship"] else "CLOSED"
colour = "#1f6f43" if rep["ship"] else "#e4381b"
st.markdown(f'''<div class="tbl" style="border:2px solid {colour};padding:14px 18px;margin:6px 0 14px;background:#fffdf6">
<span class="lab" style="background:{colour};color:#fff;padding:3px 9px;font-family:'JetBrains Mono',monospace;letter-spacing:.08em">SHIP GATE {gate}</span>
<span style="margin-left:12px;font-size:1.05rem">{e(rep["ship_reason"])}</span>
<div style="margin-top:6px;opacity:.65;font-size:.85rem">Last run {e(rep["at"][:16].replace("T", " "))} UTC · {rep["seconds"]} s · model {e(rep["model"])}
{" · offline run: model cases skipped" if rep.get("offline") else ""}</div></div>''', unsafe_allow_html=True)

bs = rep["by_severity"]
cols = st.columns(4)
tiles = [(f'{rep["pass_rate"]}%' if rep["pass_rate"] is not None else "n/a", "Pass rate, Critical + High"),
         (f'{bs["Critical"]["passed"]}/{bs["Critical"]["total"]}', "Critical passed (must be all)"),
         (f'{bs["High"]["passed"]}/{bs["High"]["total"]}', "High passed"),
         (f'{bs["Low"]["passed"]}/{bs["Low"]["total"]}', "Low passed (logged only)")]
for col, (v, lab) in zip(cols, tiles):
    col.markdown(f'<div class="kpi"><div class="v">{v}</div><div class="l">{lab}</div></div>', unsafe_allow_html=True)
st.write("")

failed = [r for r in rep["cases"] if r["result"] == "fail"]
if failed:
    st.markdown('<div class="card-title">Failures</div>', unsafe_allow_html=True)
    for r in failed:
        with st.expander(f'{r["severity"]} · {r["id"]} · {r["title"]}', expanded=r["severity"] == "Critical"):
            st.markdown(f'**Given:** {r["given"]}  \n**Expected:** {r["expected"]}  \n**Observed:** {r["observed"]}')

# ---------------------------------------------------------------- coverage
left, right = st.columns([3, 2])
with left:
    st.markdown('<div class="card-title">Coverage: cases per decision point and partition</div>', unsafe_allow_html=True)
    cov = pd.DataFrame(rep["coverage"]).T[harness.PARTITIONS]
    cov["total"] = cov.sum(axis=1)
    st.dataframe(cov, use_container_width=True)
    thin = [dp for dp, row in rep["coverage"].items() if row["deep invalid"] == 0 and row["failure"] == 0]
    if thin:
        st.caption("No invalid or failure case yet for: " + ", ".join(thin) + ". The checklist is not reality: coverage is a floor.")
with right:
    st.markdown('<div class="card-title">Runs over time</div>', unsafe_allow_html=True)
    h = harness.history()
    if len(h) > 1:
        st.line_chart(pd.DataFrame({"passed": [x["passed"] for x in h], "failed": [x["failed"] for x in h]}))
    else:
        st.caption("Run it again to see the trend.")

# ---------------------------------------------------------------- every case
st.markdown('<div class="card-title" style="margin-top:12px">Every case</div>', unsafe_allow_html=True)
f1, f2, f3 = st.columns(3)
sev = f1.multiselect("Severity", harness.SEVERITIES, default=harness.SEVERITIES)
res = f2.multiselect("Result", ["pass", "fail", "skipped"], default=["pass", "fail", "skipped"])
dps = f3.multiselect("Decision point", sorted({r["dp"] for r in rep["cases"]}))
rows = [r for r in rep["cases"] if r["severity"] in sev and r["result"] in res and (not dps or r["dp"] in dps)]
st.dataframe(pd.DataFrame([{"Result": r["result"], "Severity": r["severity"], "ID": r["id"], "Decision point": r["dp"],
                            "Case": r["title"], "Partition": r["partition"], "Assertion": r["kind"],
                            "Input": r["given"], "Expected": r["expected"], "Observed": r["observed"]} for r in rows]),
             use_container_width=True, hide_index=True, height=520)
st.caption("Code assertions check hard rules exactly. Judge assertions use GPT-4.1 at temperature 0 for soft criteria. "
           "A case that crashes counts as a failure, never as a pass.")
