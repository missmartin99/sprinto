"""Demo Day screen: everything on one page, updating on its own. No refresh button.

1 ICP-fit companies   2 Review and send   3 Counters   4 Conversations   5 The agent's reading
6 Action log          7 Meetings          8 Disagreement score
"""
import html
import json
import re
from datetime import datetime, timezone

import altair as alt
import pandas as pd
import streamlit as st

import ui
from lead_agent import agent, autopilot, config, db, emailer, feedback, live, pipeline, prepare, sender

st.set_page_config(page_title="Live", page_icon="●", layout="wide")
db.init()
ui.shell()
e = html.escape


@st.cache_resource
def _boot() -> bool:
    autopilot.ensure_running()          # the background watcher that reads replies and answers them
    return True


_boot()


def title(n: int, text: str) -> str:
    return f'<div class="card-title"><span class="pn">{n}</span>{e(text)}</div>'


def tidy(text: str, limit: int = 380) -> str:
    """Email text for display: no runs of blank lines, trimmed."""
    t = re.sub(r"[ \t]+\n", "\n", text.strip())
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"\n\s*\n(?=\s*\d\.\s)", "\n", t)            # keep a numbered list of times tight
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + " …"


def slug(label: str) -> str:
    return "l-" + label.lower().replace(" ", "-")


# ---------------------------------------------------------------- header
top_l, top_r = st.columns([4, 2], vertical_alignment="bottom")
with top_l:
    ui.header("Live results", f"Sending as {config.SENDER_NAME or 'you'} · every email goes to {live.target_address()}")
with top_r:
    on = agent.autopilot_on()
    want = st.toggle("Autonomous replies", value=on, help="The agent reads each reply and answers it without a click. "
                     "First emails always wait for your Send. Only ever to the one inbox above.")
    if want != on:
        db.set_meta("autopilot", "1" if want else "0")
        st.rerun()


@st.fragment(run_every=3)
def status_strip():
    if config.EMAIL_MODE in ("test", "evaluate") and (why := sender.token_problem()):
        st.error(f"Email cannot be sent: {why}")
    p = prepare.status()
    if p["state"] == "running":
        st.markdown(f'<span class="livepill"><i></i>Preparing: {e(p["step"] or "")} · {p["seconds"]} s · you can keep talking, this updates itself</span>', unsafe_allow_html=True)
    elif p["state"] == "error":
        st.markdown(f'<span class="livepill bad"><i></i>Preparation failed: {e(p["error"][:100])}</span>', unsafe_allow_html=True)
    err = db.get_meta("autopilot_error")
    last = db.get_meta("autopilot_last")
    if agent.autopilot_on() and last:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds()
        if age > 20:
            st.warning(f"The reply watcher has not checked the inbox for {age:.0f} seconds. It may have stopped: check the Render logs.")
    try:
        diag = json.loads(db.get_meta("inbox_diag", "{}") or "{}")
    except ValueError:
        diag = {}
    if diag.get("from_evaluator_unmatched"):
        st.info(f"{diag['from_evaluator_unmatched']} message(s) from {diag['partner']} could not be matched to any company email.")
    if err:
        pill = f'<span class="livepill bad"><i></i>Watcher error: {e(err[:80])}</span>'
    elif agent.autopilot_on():
        pill = f'<span class="livepill"><i></i>Live · updates without refresh · watching since {live.ist(last) or "…"}</span>'
    else:
        pill = '<span class="livepill off"><i></i>Autonomous replies are off · replies wait for you</span>'
    st.markdown(pill, unsafe_allow_html=True)


bar_l, bar_r = st.columns([3, 2], vertical_alignment="center")
with bar_l:
    status_strip()
with bar_r:
    if prepare.status()["state"] != "running" and st.button("Prepare demo: find leads, write emails", width="stretch", help="Runs in the background. Do this before you present."):
        prepare.start()
        st.rerun()
st.write("")


# ---------------------------------------------------------------- row 1: companies | review and send
@st.fragment(run_every=3)
def icp_panel():
    rows = live.icp_fit()
    body = ""
    for r in rows[:5]:
        links = " ".join(f'<a href="{e(u)}" target="_blank">source {i}</a>' for i, u in enumerate(r["sources"], 1))
        why = re.split(r"(?<=[.!?])\s", r["why"].strip())[0]
        why = why if len(why) <= 130 else why[:127].rsplit(" ", 1)[0] + "…"
        if r["poc_name"]:
            addr = f'<div class="muted" style="word-break:break-all">{e(r["poc_email"])}</div>' if r["poc_email"] else ""
            contact = f'<b>{e(r["poc_name"])}</b><div class="muted">{e(r["poc_role"] or "")}</div>{addr}<span class="demo">Demo only</span>'
        else:
            contact = '<span class="muted">no contact yet</span>'
        body += (f'<tr><td><b>{e(r["name"])}</b><div class="muted">{e(r["funding_stage"] or "")} · score {r["score"]}</div></td>'
                 f'<td>{e(why)}<div style="margin-top:4px">{links}</div></td><td>{contact}</td></tr>')
    st.markdown(f'<div class="panel">{title(1, f"ICP-fit companies ({len(rows)}, minimum {config.MIN_ICP_FIT})")}'
                f'<table class="tbl"><tr><th>Company</th><th>Why it fits</th><th>Contact</th></tr>'
                f'{body or "<tr><td colspan=3 class=muted>None yet. Press Prepare demo.</td></tr>"}</table>'
                f'<div class="muted" style="margin-top:8px">Every email goes to {e(live.target_address())}, never to the contact.</div></div>', unsafe_allow_html=True)
    if len(rows) < config.MIN_ICP_FIT:
        st.warning(f"Only {len(rows)} ICP-fit so far, the target is {config.MIN_ICP_FIT}.")
        if st.button("Run another qualification pass", type="primary"):
            prepare.start(fresh=False)           # same run: keep what is already here
            st.rerun(scope="app")
    elif not live.review_queue() and any(r["poc_name"] for r in rows):
        with db.connect() as c:
            undrafted = c.execute("""SELECT COUNT(*) FROM daily_records r WHERE r.decision='qualify' AND r.poc_name IS NOT NULL AND r.id>?
                AND r.id IN (SELECT MAX(id) FROM daily_records GROUP BY company_id)
                AND NOT EXISTS (SELECT 1 FROM drafts d WHERE d.record_id=r.id AND d.status!='rejected' AND d.practice=0)""", (db.session_marks()[0],)).fetchone()[0]
        if undrafted and st.button(f"Draft emails for {undrafted} ICP-fit compan{'y' if undrafted == 1 else 'ies'}"):
            with st.spinner("Drafting…"):
                emailer.draft_all()
            st.rerun(scope="app")


@st.fragment
def review_panel():
    queue = live.review_queue()
    st.markdown(f'<div class="panel" style="padding-bottom:6px">{title(2, "Review and send")}</div>', unsafe_allow_html=True)
    if not queue:
        st.caption("No first emails waiting. Draft them from the ICP-fit panel.")
        return
    d = queue[0] if len(queue) == 1 else next(x for x in queue if x["company"] == st.selectbox(
        "Draft", [x["company"] for x in queue], label_visibility="collapsed"))
    did = d["id"]
    st.markdown(f'<div class="k">To (fixed)</div><div style="margin-bottom:6px"><b>{e(live.target_address())}</b></div>', unsafe_allow_html=True)
    flags = json.loads(d["flags"] or "[]")
    if flags:
        st.markdown("".join(f'<span class="flag">⚠ {e(f)}</span>' for f in flags), unsafe_allow_html=True)
    subj = st.text_input("Subject", d["subject"], key=f"lsub{did}")
    body = st.text_area("Body", d["body"], height=230, key=f"lbody{did}")
    changed = (subj.strip(), body.strip()) != (d["subject"].strip(), d["body"].strip())
    why = st.multiselect("Why did you change it?", feedback.WHY_TAGS, key=f"lwhy{did}") if changed else []
    a, b = st.columns(2)
    if a.button("Approve and send", type="primary", key=f"lok{did}", width="stretch"):
        if changed and not why:
            st.error("Pick at least one reason for the edit. It teaches the drafter.")
        else:
            try:
                feedback.record_review(did, "edited" if changed else "approved", subj, body, why, "")
                res = sender.send_draft(did)
                st.toast(f"{d['company']}: {res['send_status']}" + (f" ({res['error']})" if res.get("error") else ""))
                st.rerun(scope="app")
            except ValueError as err:
                st.error(str(err))
    if b.button("Reject", key=f"lno{did}", width="stretch"):
        feedback.record_review(did, "rejected", subj, body, why or ["other"], "")
        st.rerun(scope="app")
    st.caption("Nothing is sent until a person clicks Send.")


# ---------------------------------------------------------------- counters (always visible)
@st.fragment(run_every=2)
def counters_panel():
    k = live.counters()
    avg = "n/a" if k["avg_seconds"] is None else f'{k["avg_seconds"]:.1f} s'
    tiles = [(k["emails"], "Emails sent"), (k["replies"], "Replies received"), (k["meetings"], "Meetings booked"), (avg, "Average agent reply time")]
    for col, (v, lab) in zip(st.columns(4), tiles):
        col.markdown(f'<div class="kpi s"><div class="v">{v}</div><div class="l">{lab}</div></div>', unsafe_allow_html=True)


counters_panel()
st.write("")


# ---------------------------------------------------------------- one tab per company
@st.fragment(run_every=2)
def company_view(draft_id: int, company: str, contact: str | None, role: str | None):
    steps = live.progress(draft_id)
    html_steps = "".join(f'<div class="step {x["state"]}"><div class="n">{"✓ " if x["state"] == "done" else "● " if x["state"] == "now" else ""}Step {i}</div><div class="t">{e(x["label"])}</div>'
                         f'<div class="d">{e(x["note"]) if x["note"] else "&nbsp;"}</div></div>' for i, x in enumerate(steps, 1))
    st.markdown(f'<div class="muted" style="margin-bottom:2px">{e(contact or "")}{" · " + e(role) if role else ""} · demo recipient {e(live.target_address())}</div>'
                f'<div class="steps">{html_steps}</div>', unsafe_allow_html=True)
    left, right = st.columns([3, 2])
    with left:
        msgs = "".join(f'<div class="msg{" in" if m["who"].startswith("Prospect") else ""}"><div class="who"><span>{e(m["who"])} · {e(m["kind"])}</span>'
                       f'<span>{live.ist(m["at"])}</span></div>{e(tidy(m["text"]))}</div>' for m in reversed(live.chain(draft_id)[-4:]))
        st.markdown(f'<div class="panel">{title(4, "Emails and replies, newest first")}{msgs or "<div class=muted>Nothing sent yet. Send the email from the Setup tab.</div>"}</div>',
                    unsafe_allow_html=True)
    with right:
        rd = live.latest_reading(draft_id)
        if rd:
            st.markdown(
                f'<div class="panel">{title(5, "How the agent read the reply")}'
                f'<span class="lab {slug(rd["label"])}">{e(rd["label"])}</span>'
                f'<div class="k" style="margin-top:10px">Why</div><div>{e(rd["reason"] or "")}</div>'
                f'<div class="k" style="margin-top:10px">Exact words</div><div class="quote">“{e(rd["quote"] or rd["reply_text"][:160])}”</div>'
                f'<div class="k" style="margin-top:10px">Action</div><div>{e((rd["tool"] or "").replace("_", " "))}</div></div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="panel">{title(5, "How the agent read the reply")}<div class="muted">No reply yet.</div></div>', unsafe_allow_html=True)
        log = "".join(f'<div class="logrow{" quiet" if x["text"].startswith("Deliberately") else ""}"><span class="tm">{live.ist(x["at"])}</span>'
                      f'<span>{e(x["text"][:130])}</span></div>' for x in live.company_log(draft_id, 6)) or '<div class="muted">Nothing yet.</div>'
        st.markdown(f'<div class="panel" style="margin-top:10px">{title(6, "What the agent did")}{log}</div>', unsafe_allow_html=True)


@st.fragment(run_every=3)
def all_activity():
    a, b, c = st.columns(3)
    log = "".join(f'<div class="logrow{" quiet" if x["text"].startswith("Deliberately") else ""}"><span class="tm">{live.ist(x["at"])}</span>'
                  f'<span><b>{e(x["company"])}</b> · {e(x["text"][:130])}</span></div>' for x in live.action_log(10)) or '<div class="muted">Nothing yet.</div>'
    a.markdown(f'<div class="panel">{title(6, "Action log")}{log}</div>', unsafe_allow_html=True)
    mrows = "".join(f'<tr><td><b>{e(m["company"])}</b></td><td>{e(m["when"])}</td><td><span class="lab l-interested">{m["invite"]}</span></td></tr>'
                    for m in live.meetings())
    b.markdown(f'<div class="panel">{title(7, "Meetings (IST)")}<table class="tbl"><tr><th>Who</th><th>When</th><th>Invite</th></tr>'
               f'{mrows or "<tr><td colspan=3 class=muted>None booked yet.</td></tr>"}</table></div>', unsafe_allow_html=True)
    dz = live.disagreement()
    with c:
        avg = "n/a" if dz["average"] is None else f'{dz["average"]:.0f}'
        st.markdown(f'<div class="panel">{title(8, "Disagreement score")}<div class="bignum">{avg}<small>average across {dz["n"]} reviews · 0 = you changed nothing</small></div></div>',
                    unsafe_allow_html=True)
        if dz["points"]:
            df = pd.DataFrame({"review": range(1, len(dz["points"]) + 1), "score": dz["points"]})
            line = alt.Chart(df).mark_line(point=True, color="#15120d").encode(
                x=alt.X("review:Q", title="Review", axis=alt.Axis(tickMinStep=1)), y=alt.Y("score:Q", scale=alt.Scale(domain=[0, 100]), title=None))
            rule = alt.Chart(pd.DataFrame({"y": [config.DISAGREEMENT_FLAG]})).mark_rule(strokeDash=[4, 4], color="#e4381b").encode(y="y:Q")
            st.altair_chart((line + rule).properties(height=130), width="stretch")


tabs = live.company_tabs()
SETUP, ALL = "Setup: companies and review", "All activity"
options = [SETUP] + [t["company"] for t in tabs] + [ALL]
if "view" not in st.session_state and st.query_params.get("view") in options:
    st.session_state["view"] = st.query_params["view"]          # deep link: ?view=Sibill
if st.session_state.get("view") not in options:
    st.session_state["view"] = SETUP
view = st.segmented_control("View", options, key="view", label_visibility="collapsed", default=SETUP)


@st.fragment(run_every=3)
def watch_for_changes():
    """New company tabs or new drafts need a full redraw of the page; everything else updates inside its own panel."""
    now = (tuple(t["draft_id"] for t in live.company_tabs()), tuple(x["id"] for x in live.review_queue()))
    if st.session_state.setdefault("seen_state", now) != now:
        st.session_state["seen_state"] = now
        st.rerun(scope="app")


if view == ALL:
    all_activity()
elif view in (None, SETUP):
    c1, c2 = st.columns([3, 2])
    with c1:
        icp_panel()
    with c2:
        review_panel()
else:
    t = next(x for x in tabs if x["company"] == view)
    company_view(t["draft_id"], t["company"], t["contact"], t["role"])
watch_for_changes()
st.markdown('<div class="foot">First emails always wait for your click. Replies are answered automatically, only to the inbox shown at the top.</div>',
            unsafe_allow_html=True)
