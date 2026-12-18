"""Lead dashboard for the growth team.   streamlit run dashboard.py

Read top to bottom: how the day went (KPIs + funnel) -> who to work first (lead queue) -> what happened
to leads we already touched (outreach pipeline).
"""
import html
import json
import re
from collections import Counter

import streamlit as st

from lead_agent import config, db, pipeline

st.set_page_config(page_title="Lead Discovery", page_icon="◎", layout="wide")
db.init()

# Palette: validated default categorical slots 1-2 (blue, orange) + neutral inks. Status badges carry icon + label.
CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1280px;}
h1, h2, h3 {letter-spacing: -0.01em;}
.muted {color: #666; font-size: 0.85rem;}
.kpi {background:#fff; border:1px solid #e6e8ec; border-radius:12px; padding:16px 18px;}
.kpi .v {font-size:2rem; font-weight:650; line-height:1.1; color:#191919;}
.kpi .l {font-size:0.8rem; color:#666; margin-top:4px;}
.card-title {font-weight:600; font-size:0.9rem; color:#191919; margin-bottom:10px;}
.panel {background:#fff; border:1px solid #e6e8ec; border-radius:12px; padding:16px 18px;}
.frow {display:flex; align-items:center; gap:10px; margin:7px 0; font-size:0.85rem;}
.frow .n {width:150px; color:#444;} .frow .c {width:28px; text-align:right; font-weight:600;}
.frow .track {flex:1; background:#eef0f3; border-radius:4px; height:10px;}
.frow .bar {background:#257de0; height:10px; border-radius:0 4px 4px 0;}
.badge {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.75rem; font-weight:600; white-space:nowrap;}
.b-qualify {background:#e3f4e6; color:#0a6b17;} .b-borderline {background:#fdf0d5; color:#8a5a00;}
.b-skip {background:#eceef1; color:#555;}  .b-parked {background:#eceef1; color:#555;} .b-no_data {background:#eceef1; color:#555;}
.chip {display:inline-block; padding:1px 8px; border-radius:6px; font-size:0.72rem; background:#eef0f3; color:#444; margin-right:4px;}
.chip.warn {background:#fdf0d5; color:#8a5a00;}
.lead-name {font-size:1.1rem; font-weight:650; color:#191919;}
.lead-name a {color:#191919; text-decoration:none; border-bottom:1px dotted #aaa;}
.why {font-size:0.88rem; color:#333; line-height:1.45; margin-top:8px;}
.score-wrap {position:relative; height:8px; background:#eef0f3; border-radius:4px; margin:8px 0 6px; display:flex; overflow:visible;}
.seg-fit {background:#257de0; border-radius:4px 0 0 4px; margin-right:2px;} .seg-need {background:#f47230; border-radius:0 4px 4px 0;}
.tick {position:absolute; top:-3px; width:2px; height:14px; background:#191919; opacity:.55;}
.score-num {font-size:1.6rem; font-weight:650; line-height:1;}
.dot {display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px;}
.quote {border-left:3px solid #d5d9df; padding:2px 10px; margin:6px 0; font-size:0.82rem; color:#333;}
.quote .s {color:#777; font-size:0.74rem;}
.contact-name {font-weight:600;}
.tip {position:relative; cursor:help; border-bottom:1px dotted #999; outline:none;}
.tip .tt {display:none; position:absolute; z-index:9999; top:150%; left:0; width:330px; background:#191919; color:#f2f2f2;
  border-radius:8px; padding:10px 12px; font-size:0.78rem; line-height:1.4; box-shadow:0 6px 20px rgba(0,0,0,.25); white-space:normal;}
.tip:hover .tt, .tip:focus .tt {display:block;}
.tt b {color:#fff;} .tt .r {display:flex; justify-content:space-between; gap:12px; margin-top:6px;}
.tt .sub {color:#b8b8b8; font-size:0.72rem; margin-top:1px;} .tt .pts {white-space:nowrap; font-weight:600;}
.tt .hd {font-weight:650; margin-bottom:2px;} .tt .miss {color:#8d8d8d;} 
[data-testid="stSidebar"] {background:#fff;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

BADGES = {"qualify": "✓ Qualified", "borderline": "◐ Needs review", "skip": "– Skipped",
          "parked": "– Parked", "no_data": "⚠ No data"}
e = html.escape


def signal_points(ev: list[dict]) -> tuple[int, int]:
    """FIT / NEED points recovered from the stored evidence labels like 'need:hiring (+20)'."""
    fit = need = 0
    for x in ev:
        m = re.match(r"(fit|need):\w+ \(\+(\d+)\)", x.get("signal", ""))
        if m:
            if m.group(1) == "fit":
                fit += int(m.group(2))
            else:
                need += int(m.group(2))
    return fit, need



# Scoring criteria shown in the hover tooltips (mirrors the Stage 2 rubric in lead_agent/config.py).
CRITERIA = {
    "fit": ("Fit: is this the kind of company Sprinto helps?", 30, [
        ("sells_to_larger_companies", "Sells to larger companies", 15, "Enterprise tier, “Contact sales”, enterprise logos, SSO/SAML"),
        ("sensitive_data", "Handles sensitive data", 10, "Finance, health, HR or customer data"),
        ("cloud_based", "Cloud-based product", 5, "Cloud hosting, API docs, integrations")]),
    "need": ("Need: do they need compliance help now?", 70, [
        ("compliance_gap", "Compliance gap", 25, "25 SOC 2/ISO “in progress” · 20 only the host's certificates · 15 vague claims or no trust page · 10 has one framework, missing another"),
        ("hiring", "Hiring", 20, "20 job post names SOC 2/ISO or first security/compliance hire · 10 first enterprise sales hire"),
        ("moving_upmarket", "Moving upmarket", 15, "New enterprise plan, large customer announced, or US/EU expansion"),
        ("recent_funding", "Recent funding", 10, "A round raised in the last 12 months")]),
}


def earned(r: dict) -> dict[str, int]:
    out = {}
    for x in r["evidence_l"]:
        m = re.match(r"(?:fit|need):(\w+) \(\+(\d+)\)", x.get("signal", ""))
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


def criteria_tip(group: str, r: dict) -> str:
    title, cap, items = CRITERIA[group]
    got = earned(r)
    rows = "".join(
        f'<div class="r"><div><span class="{"" if got.get(k) else "miss"}">{e(label)}</span><div class="sub">{e(sub)}</div></div>'
        f'<div class="pts {"" if got.get(k) else "miss"}">{got.get(k, 0)}/{mx}</div></div>' for k, label, mx, sub in items)
    return f'<span class="tt"><div class="hd">{e(title)}</div>Max {cap} points. This company: <b>{r[group]}/{cap}</b>{rows}</span>'


def line_tip() -> str:
    return ('<span class="tt"><div class="hd">How the decision is made</div>'
            '<div class="r"><div>65 or more</div><div class="pts">Qualified</div></div><div class="sub">Find the contact and draft the email</div>'
            '<div class="r"><div>45 to 64</div><div class="pts">Needs review</div></div><div class="sub">A human decides</div>'
            '<div class="r"><div>Below 45</div><div class="pts">Skipped</div></div>'
            '<div class="sub" style="margin-top:8px">Always skipped: not B2B software, not Series A–C, a competitor/auditor, or no longer operating. '
            'Parked: already holds both SOC 2 and ISO 27001, or a rival such as Vanta or Drata runs their trust centre.</div></span>')


def load(r: dict) -> dict:
    r["reasons_l"] = json.loads(r["reasons"] or "[]")
    r["evidence_l"] = json.loads(r["evidence"] or "[]")
    r["fit"], r["need"] = signal_points(r["evidence_l"])
    r["decision"] = r.get("decision") or ("qualify" if r["icp_fit"] else "skip")
    return r


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown("### ◎ Lead Discovery")
    st.caption("Series A–C B2B SaaS · Sprinto ICP")
    if st.button("▶ Run workflow now", use_container_width=True, type="primary"):
        with st.spinner("Running the pipeline (about 3 minutes)…"):
            pipeline.run_daily()
        st.rerun()
    st.divider()
    only_contact = st.toggle("Only leads with a contact email", value=False)
    query = st.text_input("Search company", placeholder="e.g. Fullcast")

all_rows = [load(r) for r in db.daily_records(icp_only=False)]
if not all_rows:
    st.title("Lead Discovery")
    st.info("No runs yet. Click **Run workflow now** in the sidebar, or run `python main.py run`.")
    st.stop()

dates = sorted({r["run_date"] for r in all_rows}, reverse=True)
stages = sorted({r["funding_stage"] for r in all_rows if r["funding_stage"]})
with st.sidebar:
    stage_filter = st.multiselect("Funding stage", stages, default=stages)

head_l, head_r = st.columns([4, 1.4])
head_l.title("Today's leads")
day = head_r.selectbox("Run date", dates, label_visibility="collapsed")
rows = [r for r in all_rows if r["run_date"] == day]
rows = [r for r in rows if (r["funding_stage"] in stage_filter or not r["funding_stage"])
        and (not query or query.lower() in r["name"].lower())]
rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))

qualified = [r for r in rows if r["decision"] == "qualify"]
review = [r for r in rows if r["decision"] == "borderline"]
rest = [r for r in rows if r["decision"] not in ("qualify", "borderline")]
ready = [r for r in qualified if r["poc_email"]]
st.markdown(f'<div class="muted">Run of {e(day)} · {len(rows)} companies shortlisted and checked</div>', unsafe_allow_html=True)
st.write("")

# ---------------------------------------------------------------- KPIs
avg = round(sum(r["score"] for r in qualified) / len(qualified)) if qualified else 0
k = st.columns(4)
for col, val, label in [(k[0], len(qualified), "Qualified leads"), (k[1], len(review), "Need your review"),
                        (k[2], len(ready), "Ready to contact (qualified + email)"), (k[3], avg, "Avg score of qualified")]:
    col.markdown(f'<div class="kpi"><div class="v">{val}</div><div class="l">{label}</div></div>', unsafe_allow_html=True)
st.write("")

# ---------------------------------------------------------------- funnel + outreach pipeline
left, right = st.columns([3, 2])
funnel = [("Shortlisted", len(rows)),
          ("Usable website data", sum(r["decision"] != "no_data" for r in rows)),
          ("Fit Sprinto's ICP", len(qualified) + len(review)),
          ("Qualified (65+)", len(qualified)),
          ("With a contact email", len(ready))]
top = max(funnel[0][1], 1)
frows = "".join(f'<div class="frow" title="{n}: {c}"><div class="n">{n}</div>'
                f'<div class="track"><div class="bar" style="width:{c / top * 100:.0f}%"></div></div>'
                f'<div class="c">{c}</div></div>' for n, c in funnel)
left.markdown(f'<div class="panel"><div class="card-title">How today\'s run narrowed down</div>{frows}</div>',
              unsafe_allow_html=True)
counts = Counter(r["status"] for r in all_rows if r["decision"] in ("qualify", "borderline"))
prow = "".join(f'<div class="frow"><div class="n">{e(s)}</div><div class="c">{counts.get(s, 0)}</div></div>'
               for s in config.STATUSES)
right.markdown(f'<div class="panel"><div class="card-title">Outreach pipeline (all runs)</div>{prow}</div>',
               unsafe_allow_html=True)
st.write("")


# ---------------------------------------------------------------- lead cards
def lead_card(r: dict):
    with st.container(border=True):
        c1, c2, c3 = st.columns([3.2, 2.2, 2.6])
        site = f'<a href="https://{e(r["domain"])}" target="_blank">{e(r["name"])}</a>' if r["domain"] else e(r["name"])
        reason = r["reasons_l"][0] if r["reasons_l"] else ""
        c1.markdown(
            f'<span class="lead-name">{site}</span>&nbsp; <span class="badge b-{r["decision"]}">{BADGES.get(r["decision"], r["decision"])}</span>'
            f'<div class="muted" style="margin-top:4px">{e(r["funding_stage"] or "")} · {e(r["sector"] or "")}</div>'
            f'<div class="why">{e(reason)}</div>', unsafe_allow_html=True)

        if r["score"] is not None:
            c2.markdown(
                f'<div class="score-num">{r["score"]}<span class="muted"> / 100</span></div>'
                f'<div class="score-wrap" title="Fit {r["fit"]}/30 · Need {r["need"]}/70 · qualify line at 65">'
                f'<div class="seg-fit" style="width:{r["fit"]}%"></div><div class="seg-need" style="width:{r["need"]}%"></div>'
                f'<div class="tick" style="left:65%"></div></div>'
                f'<div class="muted"><span class="tip" tabindex="0"><span class="dot" style="background:#257de0"></span>Fit {r["fit"]}/30{criteria_tip("fit", r)}</span> &nbsp; '
                f'<span class="tip" tabindex="0"><span class="dot" style="background:#f47230"></span>Need {r["need"]}/70{criteria_tip("need", r)}</span> &nbsp; '
                f'<span class="tip" tabindex="0" style="opacity:.75">65 = qualify{line_tip()}</span></div>',
                unsafe_allow_html=True)
        else:
            c2.markdown('<div class="muted">Not scored: no usable website data.<br>Check the company manually.</div>',
                        unsafe_allow_html=True)

        if r["poc_name"]:
            weak = (r["poc_tier"] or "").startswith(("CTO", "CEO"))    # final-fallback contacts: not a compliance stakeholder
            src = r.get("poc_source") or ""
            link = src.split(": ", 1)[1] if src.startswith("Web search: ") else ""
            c3.markdown(f'<span class="contact-name">{e(r["poc_name"])}</span><div class="muted">{e(r["poc_role"] or "")}</div>'
                        f'<span class="chip{" warn" if weak else ""}">{e(r["poc_tier"] or "")}</span>'
                        + (f'<span class="chip"><a href="{e(link)}" target="_blank">source</a></span>' if link else
                           f'<span class="chip">{e(src)}</span>' if src else ""), unsafe_allow_html=True)
            if r["poc_email"]:
                c3.code(r["poc_email"], language=None)
            else:
                c3.markdown('<div class="muted">Email still needed (found via web search; verify the person first).</div>',
                            unsafe_allow_html=True)
        elif r["decision"] == "qualify":
            c3.markdown('<div class="muted">No contact found. Find one manually.</div>', unsafe_allow_html=True)
        if r["decision"] in ("qualify", "borderline"):
            new = c3.selectbox("Status", config.STATUSES, key=f"s{r['id']}", label_visibility="collapsed",
                               index=config.STATUSES.index(r["status"]) if r["status"] in config.STATUSES else 0)
            if new != r["status"]:
                db.update_status(r["id"], new)
                st.rerun()

        with st.expander("Evidence"):
            if not r["evidence_l"]:
                st.caption("No evidence recorded.")
            for ev in r["evidence_l"]:
                st.markdown(f'<div class="quote">“{e(str(ev.get("quote", ""))[:300])}”<div class="s">{e(ev.get("signal", ""))} · {e(str(ev.get("source", "")))}</div></div>',
                            unsafe_allow_html=True)
            for extra in r["reasons_l"][1:]:
                st.caption(extra)
            if r["source_url"]:
                st.caption(f"Funding news: {r['source_url']}")


def show(items: list[dict], empty: str):
    if only_contact:
        items = [r for r in items if r["poc_email"]]
    if not items:
        st.caption(empty)
    for r in items:
        lead_card(r)


t1, t2, t3 = st.tabs([f"Qualified ({len(qualified)})", f"Needs review ({len(review)})", f"Skipped / no data ({len(rest)})"])
with t1:
    show(qualified, "No qualified leads in this run.")
    if qualified:
        import pandas as pd
        df = pd.DataFrame([{"company": r["name"], "domain": r["domain"], "stage": r["funding_stage"], "score": r["score"],
                            "contact": r["poc_name"], "role": r["poc_role"], "email": r["poc_email"], "status": r["status"]}
                           for r in qualified])
        st.download_button("⬇ Download qualified leads (CSV)", df.to_csv(index=False), f"qualified_{day}.csv", "text/csv")
with t2:
    st.caption("Close to the line. Read the reason and evidence, then decide whether to pursue.")
    show(review, "Nothing needs review.")
with t3:
    show(rest, "Nothing here.")
