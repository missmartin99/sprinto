"""Is the loop closing? The disagreement score, the corrections in memory, and what would be retrieved."""
import html
import json

import altair as alt
import pandas as pd
import streamlit as st

from lead_agent import config, db, emailer, feedback
import ui

st.set_page_config(page_title="Feedback loop", page_icon="↻", layout="wide")
db.init()
ui.shell()
e = html.escape
ui.header("Feedback loop", "Every approve, edit or reject is kept and used to improve the next draft.")
st.write("")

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

st.subheader("Disagreement over time")
hist = feedback.history()
marks = feedback.changes()
if not hist:
    st.info("No reviewed drafts yet. The graph starts with your first review.")
else:
    rounds = pd.DataFrame(feedback.by_round())
    st.markdown("**Average disagreement per round**")
    base_r = alt.Chart(rounds).encode(x=alt.X("name:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                                      y=alt.Y("average:Q", title="0-100, lower is better", scale=alt.Scale(domain=[0, 100])),
                                      tooltip=["name", "average", "n", "untouched"])
    st.altair_chart((base_r.mark_bar(color="#5b5bf0", size=48, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                     + base_r.mark_text(dy=-8, color="#191919", fontWeight="bold").encode(text="average:Q")).properties(height=260),
                    width="stretch")
    st.caption("Each bar is the average of that round's reviews. A practice round redrafts the same leads, so it shows "
               "the drafter following your feedback; new leads are the stronger test.")
    st.markdown("**Every review, in order**")
    df = pd.DataFrame(hist)
    df["date"] = df["reviewed_at"].str[:10]
    x = alt.X("n:Q", title="Review number (oldest to newest)", axis=alt.Axis(tickMinStep=1, format="d"),
              scale=alt.Scale(domain=[0.5, max(len(df), 5) + 0.5], nice=False))
    y = alt.Y("disagreement:Q", title="Disagreement (lower is better)", scale=alt.Scale(domain=[0, 100]))
    tip = ["n", "date", "company", "status", "disagreement", "quantity", "magnitude", "trend"]
    base = alt.Chart(df)
    layers = [base.mark_point(size=80, filled=True, color="#5b5bf0", opacity=0.45).encode(x=x, y=y, tooltip=tip),
              base.mark_line(color="#5b5bf0", strokeWidth=2).encode(x=x, y=alt.Y("trend:Q"), tooltip=tip),
              alt.Chart(pd.DataFrame({"f": [config.DISAGREEMENT_FLAG]})).mark_rule(strokeDash=[5, 4], color="#999").encode(y="f:Q")]
    if marks:
        md = pd.DataFrame([{"at": m["after_n"] + 0.5, "label": m["label"], "change": m["note"]} for m in marks])
        layers.append(alt.Chart(md).mark_rule(color="#555").encode(x="at:Q", tooltip=["label", "change"]))
        layers.append(alt.Chart(md).mark_text(align="left", dx=4, fontWeight="bold", color="#555").encode(
            x="at:Q", y=alt.value(10), text="label:N", tooltip=["label", "change"]))
    st.altair_chart(alt.layer(*layers), width="stretch")
    st.caption(f"Dots: each review. Line: average of the last {config.TREND_WINDOW}. Dashed: flag level "
               f"{config.DISAGREEMENT_FLAG}. Vertical lines: changes you made to the drafter.")

    st.markdown("**What drives the score**")
    parts = df.melt(id_vars=["n", "date", "company"], value_vars=["quantity", "magnitude"], var_name="measure",
                    value_name="value").dropna()
    st.altair_chart(alt.Chart(parts).mark_line(point=True, strokeWidth=2).encode(
        x=x, y=alt.Y("value:Q", title="0-100", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("measure:N", title=None, scale=alt.Scale(domain=["quantity", "magnitude"], range=["#5b5bf0", "#ff7a59"]),
                        legend=alt.Legend(orient="top")),
        tooltip=["n", "date", "company", "measure", "value"]).properties(height=260), width="stretch")
    st.caption(f"Score = {config.SCORE_WEIGHT_QUANTITY:.0%} quantity (share of words changed) + "
               f"{config.SCORE_WEIGHT_MAGNITUDE:.0%} magnitude (how far the meaning moved). Approved = 0, rejected = 100.")
    with st.expander("Data table"):
        st.dataframe(df[tip], hide_index=True, width="stretch")
    st.download_button("Export review history (CSV)", df[tip].to_csv(index=False), "disagreement_history.csv", "text/csv")

st.markdown("**Changes to the drafter**")
for m in marks:
    st.markdown(f"**{m['label']}** · {m['changed_at'][:10]} · after review {m['after_n']}: {e(m['note'])}")
with st.form("change", clear_on_submit=True):
    note = st.text_input("Log a change you just made", placeholder="e.g. Banned the phrase 'move upmarket'")
    if st.form_submit_button("Add to graph") and note.strip():
        feedback.log_change(note)
        st.rerun()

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
st.caption("A falling score is encouraging, "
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
