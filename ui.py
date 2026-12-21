"""Shared look for the dashboard and its pages."""
import html

import streamlit as st

from lead_agent import config, db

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
/* ---- app shell ---- */
html, body, [class*="css"], .stApp {font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer, [data-testid="stStatusWidget"] {display:none !important; visibility:hidden;}
header[data-testid="stHeader"] {background:transparent; height:0;}
.block-container {padding-top: 1.6rem !important; padding-bottom: 3rem; max-width: 1240px;}
[data-testid="stSidebar"] {border-right:1px solid #e6e8ec;}
[data-testid="stSidebar"] > div:first-child {padding-top: 0.6rem;}
.brand {display:flex; align-items:center; gap:10px; padding:6px 4px 18px;}
.brand .logo {width:34px; height:34px; border-radius:9px; background:#257de0; color:#fff; display:flex; align-items:center; justify-content:center; font-size:1.1rem;}
.brand .bn {font-weight:700; font-size:1rem; color:#191919; line-height:1.1;} .brand .bs {font-size:0.72rem; color:#777;}
[data-testid="stPageLink"] a {border-radius:8px; padding:7px 10px; font-weight:500;}
[data-testid="stPageLink"] a:hover {background:#f0f3f7;}
[data-testid="stPageLink"] a[aria-current="page"] {background:#e9f1fc; color:#1a5fb4; font-weight:650;}
.modepill {display:inline-block; font-size:0.74rem; padding:5px 10px; border-radius:8px; line-height:1.35;}
.modepill.test {background:#e3f4e6; color:#0a6b17;} .modepill.sim {background:#eef0f3; color:#555;}
.page-title {font-size:1.75rem; font-weight:700; letter-spacing:-0.02em; color:#191919; line-height:1.15; margin:0;}
.page-sub {color:#666; font-size:0.92rem; margin-top:4px;}
.rule {height:1px; background:#e6e8ec; margin:6px 0 18px;}

/* ---- action tiles ---- */
.act {background:#fff; border:1px solid #e6e8ec; border-radius:12px; padding:14px 18px 12px; border-left:4px solid #d5d9df; min-height:96px;}
.act.hot {border-left-color:#257de0;} .act.warm {border-left-color:#f47230;} .act.done {border-left-color:#2e9e4f;}
.act .v {font-size:1.9rem; font-weight:700; line-height:1.05; color:#191919;}
.act .l {font-size:0.82rem; color:#555; margin-top:3px; font-weight:500;}
.act .h {font-size:0.74rem; color:#888; margin-top:2px;}

/* ---- run summary ---- */
.steps {display:flex; align-items:stretch; gap:0;}
.step {flex:1; padding:2px 14px; border-right:1px solid #eceef1;} .step:last-child {border-right:none;}
.step .v {font-size:1.5rem; font-weight:700; color:#191919; line-height:1.1;} .step .l {font-size:0.76rem; color:#666;}
.step .p {font-size:0.7rem; color:#999;}
.pipe {display:flex; flex-wrap:wrap; gap:6px; margin-top:12px;}
.pill {font-size:0.76rem; padding:3px 10px; border-radius:999px; background:#eef0f3; color:#555;}
.pill b {color:#191919;} .pill.on {background:#e9f1fc; color:#1a5fb4;} .pill.on b {color:#1a5fb4;}

/* ---- lead cards ---- */
.why2 {font-size:0.86rem; color:#333; line-height:1.45; margin-top:8px; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden;}
.rank {display:inline-block; min-width:22px; height:22px; line-height:22px; text-align:center; border-radius:6px; background:#f0f3f7; color:#555; font-size:0.74rem; font-weight:700; margin-right:8px;}
.dstate {display:inline-block; font-size:0.78rem; font-weight:600; padding:4px 10px; border-radius:8px; background:#eef0f3; color:#444;}
.dstate.pending {background:#fdf0d5; color:#8a5a00;} .dstate.ok {background:#e3f4e6; color:#0a6b17;} .dstate.err {background:#fde4e4; color:#9a1c1c;}
.empty {text-align:center; padding:44px 20px; color:#666; background:#fff; border:1px dashed #d5d9df; border-radius:12px;}
.empty .big {font-size:2rem;} .empty .t {font-weight:650; color:#191919; margin-top:6px;}
.foot {color:#999; font-size:0.74rem; text-align:center; margin-top:36px;}
div[data-testid="stVerticalBlockBorderWrapper"] {border-radius:12px; background:#fff;}
.stButton > button {border-radius:8px; font-weight:600;}
</style>
"""

def apply_css():
    st.markdown(CSS, unsafe_allow_html=True)


def pending_count() -> int:
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]


def shell():
    """Sidebar shared by every page: brand, navigation, send-mode notice."""
    apply_css()
    with st.sidebar:
        st.markdown('<div class="brand"><div class="logo">◎</div><div><div class="bn">Lead Agent</div>'
                    '<div class="bs">Sprinto · Series A–C B2B SaaS</div></div></div>', unsafe_allow_html=True)
        n = pending_count()
        st.page_link("dashboard.py", label="Leads", icon=":material/target:")
        st.page_link("pages/1_Review_drafts.py", label="Review drafts" + (f" · {n}" if n else ""), icon=":material/mark_email_unread:")
        st.page_link("pages/3_Conversations.py", label="Conversations", icon=":material/forum:")
        st.page_link("pages/2_Feedback_loop.py", label="Feedback loop", icon=":material/monitoring:")
        st.write("")
        if config.EMAIL_MODE == "evaluate":
            st.markdown(f'<span class="modepill test">● Evaluation mode<br>Approved emails go only to {html.escape(config.EVAL_INBOX_EMAIL or "(not set)")}.</span>', unsafe_allow_html=True)
        elif config.EMAIL_MODE == "test":
            st.markdown('<span class="modepill test">● Test mode<br>Approved emails go to your own inbox only.</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="modepill sim">● Simulation mode<br>Approved emails are saved as files, not sent.</span>', unsafe_allow_html=True)
        st.caption("Nothing is sent without your approval, and never to a prospect.")


def header(title: str, sub: str = ""):
    st.markdown(f'<div class="page-title">{html.escape(title)}</div>' + (f'<div class="page-sub">{html.escape(sub)}</div>' if sub else ""),
                unsafe_allow_html=True)
