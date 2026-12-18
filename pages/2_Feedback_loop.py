"""Is the loop closing? The disagreement score, the corrections in memory, and what would be retrieved."""
import html
import json

import streamlit as st

from lead_agent import config, db, emailer, feedback
from ui import apply_css

st.set_page_config(page_title="Feedback loop", page_icon="↻", layout="wide")
db.init()
apply_css()
e = html.escape
st.title("Feedback loop")
st.caption("Every approve, edit or reject is the reviewer's judgement. The loop keeps it and uses it on the next draft.")

o = feedback.overall()
k = st.columns(4)
fmt = lambda v: "n/a" if v is None else f"{v:.0f}"
pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"
for col, val, lab in [(k[0], o["n"], "Reviewed drafts"), (k[1], pct(o["edit_rate"]), "Edit rate"),
                      (k[2], pct(o["reject_rate"]), "Rejection rate"), (k[3], fmt(o["avg_d"]), "Disagreement score (0-100, lower is better)")]:
    col.markdown(f'<div class="kpi"><div class="v">{val}</div><div class="l">{lab}</div></div>', unsafe_allow_html=True)
st.write("")
st.markdown(f'<div class="muted">{o["pending"]} draft(s) awaiting review · {o["corrections"]} correction(s) in memory · '
            f'a score appears once a segment has at least {config.DISAGREEMENT_MIN_N} reviewed drafts in a week · '
            f'flagged above {config.DISAGREEMENT_FLAG}</div>', unsafe_allow_html=True)
st.write("")

st.subheader("Disagreement by week and contact segment")
ws = feedback.weekly_scores()
if not ws:
    st.info("No reviewed drafts yet. Review a few on the **Review drafts** page and this fills in.")
bars = ""
for r in ws:
    if r["shown"]:
        bars += (f'<div class="bar-row{" alert" if r["flag"] else ""}"><div style="width:230px">{e(r["week"])} · {e(r["segment"] or "?")} '
                 f'<span class="muted">(n={r["n"]})</span></div><div class="t"><div class="f" style="width:{r["avg_d"]:.0f}%"></div></div>'
                 f'<div style="width:190px">{r["avg_d"]:.0f} {"⚠ above " + str(config.DISAGREEMENT_FLAG) if r["flag"] else ""}'
                 f' <span class="muted">· edited {r["edit_rate"] * 100:.0f}% · rejected {r["reject_rate"] * 100:.0f}%</span></div></div>')
    else:
        bars += (f'<div class="bar-row"><div style="width:230px">{e(r["week"])} · {e(r["segment"] or "?")}</div>'
                 f'<div class="muted">{r["n"]} of {config.DISAGREEMENT_MIN_N} reviewed: too few to show a score</div></div>')
if bars:
    st.markdown(f'<div class="panel">{bars}</div>', unsafe_allow_html=True)
st.caption("Scoring: approved untouched = 0, edited = share of the text changed, rejected = 100. A falling score is encouraging, "
           "but it is not a licence to remove the reviewer: tired reviewers approve more, and rare high-stakes cases can get "
           "worse unnoticed. Keep reviewing a sample.")

st.subheader("Corrections in memory")
with db.connect() as c:
    corr = [dict(r) for r in c.execute("SELECT * FROM corrections ORDER BY id DESC")]
if not corr:
    st.caption("None yet. Each edit or rejection with its reason is stored here as a before/after pair plus its context.")
for x in corr:
    tags = ", ".join(json.loads(x["why_tags"] or "[]"))
    with st.expander(f"#{x['id']} · {x['action']} · {x['segment']} · {x['stage'] or ''} · {tags}"):
        st.markdown(f'<div class="muted">Situation (what is searched): {e(x["situation"] or "")}</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        c1.markdown(f'<div class="muted">System drafted</div><div class="mail">{e(x["before_body"] or "")}</div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="muted">Human sent</div><div class="mail">{e(x["after_body"] or "(rejected)")}</div>', unsafe_allow_html=True)
        st.caption(f"Changed: {', '.join(json.loads(x['changed_parts'] or '[]'))} · Why: {tags} {x['why_note'] or ''}")

st.subheader("What would be retrieved for a lead?")
st.caption(f"Before drafting, the top {config.RETRIEVE_K} corrections for the contact segment are found with hybrid search "
           f"(exact words and meaning), newer ones weighted higher. Anything scoring below {config.RETRIEVE_FLOOR} is not passed on.")
with db.connect() as c:
    leads = [dict(r) for r in c.execute("""SELECT r.id, c.name, r.poc_name FROM daily_records r JOIN companies c ON c.id=r.company_id
                                            WHERE r.decision='qualify' AND r.poc_name IS NOT NULL ORDER BY r.id DESC""")]
if leads:
    pick = st.selectbox("Lead", leads, format_func=lambda x: f"{x['name']} · {x['poc_name']}")
    if st.button("Preview retrieval"):
        rec = emailer._record(pick["id"])
        ctx = emailer.build_context(rec, emailer.build_facts(rec))
        hits = feedback.retrieve(ctx)
        st.markdown(f'<div class="muted">Situation: {e(feedback.situation_text(ctx))}</div>', unsafe_allow_html=True)
        if not hits:
            st.info("Nothing above the score floor, so nothing would be passed to the drafting model.")
        for h in hits:
            st.write(f"score {h['score']:.2f} · {h['action']} · {h['why_note'] or h['why_tags']}")
