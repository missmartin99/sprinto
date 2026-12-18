"""Shared look for the dashboard and its pages."""
import streamlit as st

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

.flag {display:inline-block; padding:2px 10px; border-radius:6px; font-size:0.75rem; font-weight:600; background:#fde4e4; color:#9a1c1c; margin:0 4px 4px 0;}
.hook {background:#f1f6fd; border:1px solid #d6e4f7; border-radius:8px; padding:8px 12px; font-size:0.84rem; color:#222;}
.hook .s {color:#667; font-size:0.74rem; margin-top:2px;}
.diff-b {background:#fdeaea; padding:1px 3px; border-radius:3px;} .diff-a {background:#e3f4e6; padding:1px 3px; border-radius:3px;}
.mail {background:#fff; border:1px solid #e6e8ec; border-radius:8px; padding:10px 14px; font-size:0.85rem; white-space:pre-wrap; color:#222;}
.bar-row {display:flex; align-items:center; gap:10px; font-size:0.85rem; margin:5px 0;}
.bar-row .t {flex:1; background:#eef0f3; border-radius:4px; height:10px;} .bar-row .f {background:#257de0; height:10px; border-radius:0 4px 4px 0;}
.bar-row.alert .f {background:#d1432f;}
</style>
"""

def apply_css():
    st.markdown(CSS, unsafe_allow_html=True)
