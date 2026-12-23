"""Demo Day screen: everything on one page, updating on its own. No refresh button.

1 ICP-fit companies   2 Review and send   3 Counters   4 Conversations   5 The agent's reading
6 Action log          7 Meetings          8 Disagreement score
"""
import html
import json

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
    p = prepare.status()
    if p["state"] == "running":
        st.markdown(f'<span class="livepill"><i></i>Preparing: {e(p["step"] or "")} · {p["seconds"]} s · you can keep talking, this updates itself</span>', unsafe_allow_html=True)
    elif p["state"] == "error":
        st.markdown(f'<span class="livepill bad"><i></i>Preparation failed: {e(p["error"][:100])}</span>', unsafe_allow_html=True)
    err = db.get_meta("autopilot_error")
    last = db.get_meta("autopilot_last")
    if err:
        pill = f'<span class="livepill bad"><i></i>Watcher error: {e(err[:80])}</span>'
    elif agent.autopilot_on():
        pill = f'<span class="livepill"><i></i>Live · updates without refresh · watching since {live.ist(last) or "…"}</span>'
    else:
        pill = '<span class="livepill off"><i></i>Autonomous replies are off · replies wait for you</span>'
    st.markdown(pill, unsafe_allow_html=True)


status_strip()
if prepare.status()["state"] != "running" and st.button("Prepare demo: find leads and write emails (runs in the background)"):
    prepare.start()
    st.rerun()
st.write("")


# ---------------------------------------------------------------- row 1: companies | review and send
@st.fragment(run_every=3)
def icp_panel():
    rows = live.icp_fit()
    body = ""
    for r in rows[:8]:
        links = " ".join(f'<a href="{e(u)}" target="_blank">source {i}</a>' for i, u in enumerate(r["sources"], 1))
        contact = (f'{e(r["poc_name"])}<div class="muted">{e(r["poc_role"] or "")}</div>' if r["poc_name"] else '<span class="muted">no contact yet</span>')
        where = e(live.target_address())
        if r["poc_email"]:
            mail = f'{e(r["poc_email"])}<span class="demo">Demo only</span><div class="muted" style="word-break:break-all">Not used. Email goes to {where}</div>'
        else:
            mail = f'<span class="muted">Not looked up (Hunter off)</span><span class="demo">Demo only</span><div class="muted" style="word-break:break-all">Email goes to {where}</div>'
        body += (f'<tr><td><b>{e(r["name"])}</b><div class="muted">{e(r["funding_stage"] or "")} · score {r["score"]}</div></td>'
                 f'<td>{e(r["why"][:230])}<div style="margin-top:4px">{links}</div></td><td>{contact}</td><td>{mail}</td></tr>')
    st.markdown(f'<div class="panel">{title(1, f"ICP-fit companies ({len(rows)}, minimum {config.MIN_ICP_FIT})")}'
                f'<table class="tbl"><tr><th>Company</th><th>Why it fits, with sources</th><th>Contact</th><th>Contact email</th></tr>'
                f'{body or "<tr><td colspan=4 class=muted>None yet. Run a qualification pass.</td></tr>"}</table></div>', unsafe_allow_html=True)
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


@st.fragment(run_every=4)
def watch_for_new_drafts():
    """The review panel is not refreshed (it would eat your edits), so reload the page when the queue changes."""
    now = tuple(x["id"] for x in live.review_queue())
    if st.session_state.setdefault("seen_queue", now) != now:
        st.session_state["seen_queue"] = now
        st.rerun(scope="app")


c1, c2 = st.columns([3, 2])
with c1:
    icp_panel()
with c2:
    review_panel()
watch_for_new_drafts()
st.write("")


# ---------------------------------------------------------------- row 2: counters
@st.fragment(run_every=2)
def counters_panel():
    k = live.counters()
    avg = "n/a" if k["avg_seconds"] is None else f'{k["avg_seconds"]:.1f} s'
    tiles = [(k["emails"], "Emails sent"), (k["replies"], "Replies received"), (k["meetings"], "Meetings booked"), (avg, "Average agent reply time")]
    cols = st.columns(4)
    for col, (v, lab) in zip(cols, tiles):
        col.markdown(f'<div class="kpi"><div class="v">{v}</div><div class="l">{lab}</div></div>', unsafe_allow_html=True)


st.markdown(f'<div class="card-title" style="margin-top:6px"><span class="pn">3</span>Counters</div>', unsafe_allow_html=True)
counters_panel()
st.write("")


# ---------------------------------------------------------------- row 3: conversations | chain | reading
@st.fragment(run_every=3)
def conversation_panels():
    convs = live.conversations()
    left, mid, right = st.columns([1.1, 1.6, 1.3])
    if not convs:
        left.markdown(f'<div class="panel">{title(4, "Conversations")}<div class="muted">Send a first email and it appears here.</div></div>',
                      unsafe_allow_html=True)
        return
    ids = [c["draft_id"] for c in convs]
    last_read = live.latest_reading()
    if "sel" not in st.session_state or st.session_state["sel"] not in ids:
        st.session_state["sel"] = (last_read or {}).get("draft_id", ids[0])
    with left:
        st.markdown(f'<div class="panel" style="padding-bottom:6px">{title(4, "Conversations")}</div>', unsafe_allow_html=True)
        for c in convs:
            sel = c["draft_id"] == st.session_state["sel"]
            st.markdown(f'<div class="conv{" sel" if sel else ""}"><b>{e(c["company"])}</b>'
                        f'<div class="muted">{e(c["contact"] or "")} · {c["emails"]} email{"s" if c["emails"] != 1 else ""}'
                        f'{" · " + str(c["pending"]) + " to approve" if c["pending"] else ""}</div>'
                        f'<span class="lab {slug(c["label"])}" style="margin-top:6px">{e(c["label"])}</span></div>', unsafe_allow_html=True)
            if not sel and st.button("Open", key=f"open{c['draft_id']}", width="stretch"):
                st.session_state["sel"] = c["draft_id"]
                st.rerun(scope="fragment")
        st.caption("New replies appear on their own.")
    sel = st.session_state["sel"]
    name = next(c["company"] for c in convs if c["draft_id"] == sel)
    with mid:
        msgs = "".join(f'<div class="msg{" in" if m["who"].startswith("Prospect") else ""}"><div class="who"><span>{e(m["who"])} · {e(m["kind"])}</span>'
                       f'<span>{live.ist(m["at"])}</span></div>{e(m["text"][:700])}</div>' for m in live.chain(sel))
        st.markdown(f'<div class="panel">{title(4, f"Full email chain: {name}")}{msgs}</div>', unsafe_allow_html=True)
    with right:
        rd = live.latest_reading(sel)
        if not rd:
            st.markdown(f'<div class="panel">{title(5, "Agent’s reading of the last reply")}<div class="muted">No reply yet.</div></div>',
                        unsafe_allow_html=True)
        else:
            others = "".join(f'<span class="lab {slug(x)} dim" style="margin:0 4px 4px 0">{e(x)}</span>'
                             for x in agent.LABELS if x != rd["label"] and x not in ("Other", "Out of office"))
            st.markdown(
                f'<div class="panel">{title(5, "Agent’s reading of the last reply")}'
                f'<div class="k">Label</div><span class="lab {slug(rd["label"])}">{e(rd["label"])}</span>'
                f'<div class="k" style="margin-top:10px">Other labels</div>{others}'
                f'<div class="k" style="margin-top:10px">Reason</div><div>{e(rd["reason"] or "")}</div>'
                f'<div class="k" style="margin-top:10px">Exact words that decided it</div><div class="quote">“{e(rd["quote"] or rd["reply_text"][:160])}”</div>'
                f'<div class="k" style="margin-top:10px">Action chosen</div><div>{e((rd["tool"] or "").replace("_", " "))}</div></div>',
                unsafe_allow_html=True)


conversation_panels()
st.write("")


# ---------------------------------------------------------------- row 4: log | meetings | disagreement
@st.fragment(run_every=3)
def bottom_panels():
    a, b, c = st.columns(3)
    log = "".join(f'<div class="logrow{" quiet" if x["text"].startswith("Deliberately") else ""}"><span class="tm">{live.ist(x["at"])}</span>'
                  f'<span><b>{e(x["company"])}</b> · {e(x["text"][:150])}</span></div>' for x in live.action_log()) \
        or '<div class="muted">Nothing yet.</div>'
    a.markdown(f'<div class="panel">{title(6, "Action log")}{log}</div>', unsafe_allow_html=True)
    ms = live.meetings()
    mrows = "".join(f'<tr><td><b>{e(m["company"])}</b><div class="muted">{e(m["contact"] or "")}</div></td><td>{e(m["when"])}</td>'
                    f'<td><span class="lab {"l-interested" if m["invite"] == "Sent" else "l-other"}">{m["invite"]}</span></td></tr>' for m in ms)
    b.markdown(f'<div class="panel">{title(7, "Meetings")}<table class="tbl"><tr><th>Who</th><th>When (IST)</th><th>Invite</th></tr>'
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


bottom_panels()
st.markdown('<div class="foot">First emails always wait for a click. Replies are answered automatically, only to the inbox shown at the top.</div>',
            unsafe_allow_html=True)
