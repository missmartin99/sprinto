"""Dashboard (actor column): view the daily record and update lead status.  streamlit run dashboard.py"""
import json

import pandas as pd
import streamlit as st

from lead_agent import config, db, pipeline

st.set_page_config(page_title="Lead Discovery", layout="wide")
db.init()
st.title("Lead Discovery & Outreach - Daily Record")

with st.sidebar:
    if st.button("Run workflow now"):
        with st.spinner("Running pipeline..."):
            pipeline.run_daily()
        st.success("Done")
    only_poc = st.checkbox("Only leads with a POC email", value=False)

show_all = st.sidebar.checkbox("Include skipped / parked / no-data", value=False)
records = db.daily_records(icp_only=not show_all)
if only_poc:
    records = [r for r in records if r["poc_email"]]
if not records:
    st.info("No ICP-fit companies yet. Run the workflow (python main.py run) or click the button.")
    st.stop()

dates = sorted({r["run_date"] for r in records}, reverse=True)
day = st.selectbox("Run date", dates)
rows = [r for r in records if r["run_date"] == day]

c1, c2, c3 = st.columns(3)
c1.metric("Qualified / borderline", f"{sum(r['decision']=='qualify' for r in rows)} / {sum(r['decision']=='borderline' for r in rows)}")
c2.metric("With POC email", sum(1 for r in rows if r["poc_email"]))
c3.metric("Avg score", round(sum(r["score"] or 0 for r in rows) / len(rows)))

df = pd.DataFrame(rows)[["name", "decision", "funding_stage", "sector", "score", "poc_name", "poc_role",
                         "poc_email", "poc_tier", "status"]]
st.dataframe(df, use_container_width=True, hide_index=True)
st.download_button("Download CSV", df.to_csv(index=False), f"leads_{day}.csv", "text/csv")

st.subheader("Evidence and status")
for r in rows:
    with st.expander(f"{r['name']} - {r['poc_email'] or 'no email'}"):
        for reason in json.loads(r["reasons"] or "[]"):
            st.write("-", reason)
        for ev in json.loads(r["evidence"] or "[]"):
            st.caption(f"[{ev.get('signal')}] \"{ev.get('quote')}\" ({ev.get('source')})")
        new = st.selectbox("Status", config.STATUSES, index=config.STATUSES.index(r["status"])
                           if r["status"] in config.STATUSES else 0, key=f"s{r['id']}")
        if new != r["status"]:
            db.update_status(r["id"], new)
            st.rerun()
