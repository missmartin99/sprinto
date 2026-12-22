"""Lead dashboard for the growth team.   streamlit run dashboard.py

Read top to bottom: how the day went (KPIs + funnel) -> who to work first (lead queue) -> what happened
to leads we already touched (outreach pipeline).
"""
import html
import json
import re
from collections import Counter

import streamlit as st

from lead_agent import config, db, emailer, pipeline

st.set_page_config(page_title="Lead Discovery", page_icon="◎", layout="wide")
db.init()

# Palette: validated default categorical slots 1-2 (blue, orange) + neutral inks. Status badges carry icon + label.
import ui  # noqa: E402

ui.shell()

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


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s\-]+", name.strip()) if p]
    return (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper() if parts else "?"


def hue(name: str) -> str:
    return ["", "a1", "a2", "a3"][sum(map(ord, name)) % 4]


RING = {"qualify": "#5b5bf0", "borderline": "#ff9f43"}


def ring(score: int, decision: str) -> str:
    col = RING.get(decision, "#b8bbd6")
    return (f'<div class="ring" style="background:conic-gradient({col} {score * 3.6}deg,#eceefa 0)">'
            f'<div class="in"><b>{score}</b><span>of 100</span></div></div>')


def load(r: dict) -> dict:
    r["reasons_l"] = json.loads(r["reasons"] or "[]")
    r["evidence_l"] = json.loads(r["evidence"] or "[]")
    r["fit"], r["need"] = signal_points(r["evidence_l"])
    r["decision"] = r.get("decision") or ("qualify" if r["icp_fit"] else "skip")
    return r


# ---------------------------------------------------------------- data
all_rows = [load(r) for r in db.daily_records(icp_only=False)]
if not all_rows:
    ui.header("Leads", "Companies that match your ideal customer profile, with a contact and a draft email.")
    st.markdown('<div class="empty"><div class="big">◎</div><div class="t">No runs yet</div>'
                'Run the workflow to find this week\'s funded companies and score them.</div>', unsafe_allow_html=True)
    if st.button("▶ Run workflow now", type="primary"):
        with st.spinner("Running the pipeline (about 3 minutes)…"):
            pipeline.run_daily()
        st.rerun()
    st.stop()

with db.connect() as _c:
    draft_state = {}
    for _r in _c.execute("SELECT record_id, status, send_status FROM drafts WHERE status!='rejected' AND practice=0 ORDER BY id"):
        draft_state[_r["record_id"]] = (_r["status"], _r["send_status"])
    pending_drafts = _c.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]

dates = sorted({r["run_date"] for r in all_rows}, reverse=True)
stages = sorted({r["funding_stage"] for r in all_rows if r["funding_stage"]})

# ---------------------------------------------------------------- header
tl, tm, tr = st.columns([6, 1.7, 1.7], vertical_alignment="center")
day = tm.selectbox("Run date", dates, label_visibility="collapsed", format_func=lambda x: f"Run: {x}")
if tr.button("▶ Run workflow", type="primary", width="stretch"):
    with st.spinner("Running the pipeline (about 3 minutes)…"):
        pipeline.run_daily()
    st.rerun()

day_rows = [r for r in all_rows if r["run_date"] == day]
day_rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
qualified = [r for r in day_rows if r["decision"] == "qualify"]
review = [r for r in day_rows if r["decision"] == "borderline"]
rest = [r for r in day_rows if r["decision"] not in ("qualify", "borderline")]
ready = [r for r in qualified if r["poc_email"]]
to_draft = [r for r in qualified if r["poc_name"] and r["id"] not in draft_state]
no_email = [r for r in qualified if r["poc_name"] and not r["poc_email"]]

# ---------------------------------------------------------------- hero
from datetime import datetime  # noqa: E402

_h = datetime.now().hour
greet = "Good morning" if _h < 12 else "Good afternoon" if _h < 18 else "Good evening"
n_q = len(qualified)
headline = (f'<em>{n_q} {"company" if n_q == 1 else "companies"}</em> worth a conversation today' if n_q
            else "No standout leads in this run")
hero_chips = "".join(f'<div class="hc"><b>{v}</b><span>{l}</span></div>' for v, l in [
    (len(day_rows), "companies screened"), (n_q, "qualified for Sprinto"), (len(review), "need your call"),
    (pending_drafts, "drafts to approve")])
st.markdown(f'''<div class="hero"><div class="eyebrow">{greet} · Sprinto growth team</div><h1>{headline}</h1>
<p>Every day the agent finds newly funded B2B SaaS companies, checks them against Sprinto's ideal customer profile,
finds the right person to contact and drafts the first email. You approve before anything goes out.</p>
<div class="chips">{hero_chips}</div></div>''', unsafe_allow_html=True)
st.write("")

# ---------------------------------------------------------------- today's actions
a = st.columns(4)
tiles = [
    (a[0], pending_drafts, "Drafts waiting for you", "Read, edit and approve", "hot" if pending_drafts else "done"),
    (a[1], len(to_draft), "Qualified, no draft yet", "Create the first email", "hot" if to_draft else "done"),
    (a[2], len(review), "Borderline: your call", "Pursue or drop", "warm" if review else "done"),
    (a[3], len(no_email), "Contact needs an email", "Verify the person, find the address", "warm" if no_email else "done"),
]
for col, val, label, hint, tone in tiles:
    col.markdown(f'<div class="act {tone}"><div class="v">{val}</div><div class="l">{label}</div><div class="h">{hint}</div></div>',
                 unsafe_allow_html=True)
if pending_drafts:
    a[0].page_link("pages/1_Review_drafts.py", label="Open review queue →")
if to_draft and a[1].button(f"✉ Draft all {len(to_draft)}", key="draft_all"):
    with st.spinner("Drafting…"):
        made = emailer.draft_all()
    st.toast(f"{len(made)} draft(s) ready for review.")
    st.rerun()
st.write("")

# ---------------------------------------------------------------- run summary
funnel = [("Shortlisted", len(day_rows)),
          ("Had usable website data", sum(r["decision"] != "no_data" for r in day_rows)),
          ("Fit Sprinto's ICP", len(qualified) + len(review)),
          ("Qualified (65+)", len(qualified)),
          ("With a contact email", len(ready))]
top = max([c for _, c in funnel] + [1])
rows_html = "".join(
    f'<div class="fun{" last" if i == len(funnel) - 1 else ""}"><div class="fl">{n}</div>'
    f'<div class="ft"><div class="fb" style="width:{max(c / top * 100, 2 if c else 0):.0f}%"></div></div><div class="fv">{c}</div></div>'
    for i, (n, c) in enumerate(funnel))
avg = round(sum(r["score"] for r in qualified) / len(qualified)) if qualified else 0
counts = Counter(r["status"] for r in all_rows if r["decision"] in ("qualify", "borderline"))
stages_html = "".join(f'<div class="stage{" on" if counts.get(s_) else ""}"><span>{e(s_)}</span><b>{counts.get(s_, 0)}</b></div>'
                      for s_ in config.STATUSES)
fl, fr = st.columns([3, 2])
fl.markdown(f'<div class="panel"><div class="card-title">From news to qualified lead'
            f'{f" · average qualified score {avg}" if qualified else ""}</div>{rows_html}</div>', unsafe_allow_html=True)
fr.markdown(f'<div class="panel"><div class="card-title">Outreach pipeline · all runs</div><div class="stages">{stages_html}</div></div>', unsafe_allow_html=True)
st.write("")

# ---------------------------------------------------------------- filters
f1, f2, f3 = st.columns([3, 3, 2], vertical_alignment="center")
query = f1.text_input("Search", placeholder="Search company", label_visibility="collapsed")
stage_filter = f2.multiselect("Funding stage", stages, default=stages, placeholder="Funding stage", label_visibility="collapsed")
only_contact = f3.toggle("Has contact email", value=False)


def visible(items):
    items = [r for r in items if (r["funding_stage"] in stage_filter or not r["funding_stage"])
             and (not query or query.lower() in r["name"].lower())]
    return [r for r in items if r["poc_email"]] if only_contact else items


# ---------------------------------------------------------------- lead cards
def next_action(r: dict, col):
    """One clear thing to do for this lead, in the right-hand column."""
    if r["decision"] != "qualify":
        return
    if not r["poc_name"]:
        col.markdown('<span class="dstate">No contact found</span>', unsafe_allow_html=True)
        return
    st_ = draft_state.get(r["id"])
    if not st_:
        if col.button("✉ Draft email", key=f"dr{r['id']}", type="primary"):
            try:
                with st.spinner("Drafting…"):
                    emailer.draft_email(r["id"])
                st.rerun()
            except ValueError as err:
                col.warning(str(err))
    elif st_[0] == "pending":
        col.markdown('<span class="dstate pending">● Draft waiting for review</span>', unsafe_allow_html=True)
        col.page_link("pages/1_Review_drafts.py", label="Review it →")
    elif st_[1] in ("sent", "simulated"):
        col.markdown(f'<span class="dstate ok">✓ {"Sent to your test inbox" if st_[1] == "sent" else "Approved (saved as file)"}</span>',
                     unsafe_allow_html=True)
    elif st_[1] == "failed":
        col.markdown('<span class="dstate err">Send failed, see Review drafts</span>', unsafe_allow_html=True)
    else:
        col.markdown('<span class="dstate ok">✓ Approved</span>', unsafe_allow_html=True)


def lead_card(r: dict, rank: int):
    with st.container(border=True):
        c1, c2, c3 = st.columns([3.1, 2.6, 2.6])
        site = f'<a href="https://{e(r["domain"])}" target="_blank">{e(r["name"])}</a>' if r["domain"] else e(r["name"])
        reason = r["reasons_l"][0] if r["reasons_l"] else ""
        c1.markdown(
            f'<span class="avatar {hue(r["name"])}">{e(initials(r["name"]))}</span><span class="lead-name">{site}</span>&nbsp; '
            f'<span class="badge b-{r["decision"]}">{BADGES.get(r["decision"], r["decision"])}</span>'
            f'<div class="muted" style="margin-top:4px">{e(r["funding_stage"] or "")} · {e(r["sector"] or "")}</div>'
            f'<div class="why2" title="{e(reason)}">{e(reason)}</div>', unsafe_allow_html=True)

        if r["score"] is not None:
            c2.markdown(
                f'<div class="scorebox">{ring(r["score"], r["decision"])}<div style="flex:1">'
                f'<div class="muted" style="font-weight:600;color:#44476b">Fit + need</div>'
                f'<div class="score-wrap" title="Fit {r["fit"]}/30 · Need {r["need"]}/70 · qualify line at 65">'
                f'<div class="seg-fit" style="width:{r["fit"]}%"></div><div class="seg-need" style="width:{r["need"]}%"></div>'
                f'<div class="tick" style="left:65%"></div></div>'
                f'<div class="muted"><span class="tip" tabindex="0"><span class="dot" style="background:#5b5bf0"></span>Fit {r["fit"]}/30{criteria_tip("fit", r)}</span> &nbsp; '
                f'<span class="tip" tabindex="0"><span class="dot" style="background:#ff7a59"></span>Need {r["need"]}/70{criteria_tip("need", r)}</span> &nbsp; '
                f'<span class="tip" tabindex="0" style="opacity:.75">65 = qualify{line_tip()}</span></div></div></div>',
                unsafe_allow_html=True)
        else:
            c2.markdown('<div class="muted">Not scored: no usable website data.<br>Check the company manually.</div>',
                        unsafe_allow_html=True)

        if r["poc_name"]:
            weak = (r["poc_tier"] or "").startswith(("CTO", "CEO", "Other"))   # fallback contacts: not a compliance stakeholder
            src = r.get("poc_source") or ""
            link = src.split(": ", 1)[1] if src.startswith("Web search: ") else ""
            c3.markdown(f'<div class="contactbox"><span class="avatar sm {hue(r["poc_name"])}">{e(initials(r["poc_name"]))}</span>'
                        f'<div class="t"><span class="contact-name">{e(r["poc_name"])}</span><div class="muted">{e(r["poc_role"] or "")}</div></div></div>'
                        f'<div style="margin:6px 0"><span class="chip{" warn" if weak else ""}">{e(r["poc_tier"] or "")}</span>'
                        + (f'<span class="chip"><a href="{e(link)}" target="_blank">source</a></span>' if link else "") + '</div>'
                        + (f'<div class="muted">{e(r["poc_email"])}</div>' if r["poc_email"] else
                           '<div class="muted" style="color:#8a5a00">No email yet: verify the person, then add one</div>'),
                        unsafe_allow_html=True)
        elif r["decision"] == "qualify":
            c3.markdown('<div class="muted">No contact found.</div>', unsafe_allow_html=True)
        next_action(r, c3)

        with st.expander("Evidence, status and notes"):
            if r["decision"] in ("qualify", "borderline"):
                new = st.selectbox("Outreach status", config.STATUSES, key=f"s{r['id']}",
                                   index=config.STATUSES.index(r["status"]) if r["status"] in config.STATUSES else 0)
                if new != r["status"]:
                    db.update_status(r["id"], new)
                    st.rerun()
            if reason:
                st.markdown(f"**Why this score.** {e(reason)}")
            if not r["evidence_l"]:
                st.caption("No evidence recorded.")
            for ev in r["evidence_l"]:
                st.markdown(f'<div class="quote">“{e(str(ev.get("quote", ""))[:300])}”<div class="s">{e(ev.get("signal", ""))} · {e(str(ev.get("source", "")))}</div></div>',
                            unsafe_allow_html=True)
            for extra in r["reasons_l"][1:]:
                st.caption(extra)
            if r["source_url"]:
                st.caption(f"Funding news: {r['source_url']}")


def show(items: list[dict], empty_title: str, empty_hint: str):
    items = visible(items)
    if not items:
        st.markdown(f'<div class="empty"><div class="t">{e(empty_title)}</div>{e(empty_hint)}</div>', unsafe_allow_html=True)
    for i, r in enumerate(items, 1):
        lead_card(r, i)


t1, t2, t3 = st.tabs([f"Qualified · {len(qualified)}", f"Needs your review · {len(review)}", f"Skipped · {len(rest)}"])
with t1:
    show(qualified, "No qualified leads match", "Try clearing the filters, or run the workflow again.")
    if qualified:
        import pandas as pd
        df = pd.DataFrame([{"company": r["name"], "domain": r["domain"], "stage": r["funding_stage"], "score": r["score"],
                            "contact": r["poc_name"], "role": r["poc_role"], "email": r["poc_email"], "status": r["status"]}
                           for r in qualified])
        st.download_button("⬇ Export qualified leads (CSV)", df.to_csv(index=False), f"qualified_{day}.csv", "text/csv")
with t2:
    st.caption("Close to the qualify line. Read the reason and evidence, then decide whether to pursue.")
    show(review, "Nothing to review", "No borderline companies in this run.")
with t3:
    st.caption("Scored too low, outside the ICP, already compliant, or no usable website data.")
    show(rest, "Nothing here", "No skipped companies in this run.")

st.markdown('<div class="foot">Scores follow the Sprinto ICP rubric: Fit (30) + Need (70). Hover any score for the breakdown.</div>',
            unsafe_allow_html=True)
