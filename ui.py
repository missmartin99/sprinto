"""Shared look for the dashboard and its pages."""
import html

import streamlit as st

from lead_agent import config, db

CSS = r"""
<style>
@font-face {font-family:"Newsreader"; src:url(app/static/fonts/Newsreader-normal.woff2) format("woff2"); font-weight:200 800; font-style:normal; font-display:swap;}
@font-face {font-family:"Newsreader"; src:url(app/static/fonts/Newsreader-italic.woff2) format("woff2"); font-weight:200 800; font-style:italic; font-display:swap;}
@font-face {font-family:"Instrument Sans"; src:url(app/static/fonts/InstrumentSans-normal.woff2) format("woff2"); font-weight:400 700; font-display:swap;}
@font-face {font-family:"JetBrains Mono"; src:url(app/static/fonts/JetBrainsMono-normal.woff2) format("woff2"); font-weight:400 700; font-display:swap;}
:root {--paper:#f3eee3; --paper2:#ebe4d4; --card:#fbf8f1; --ink:#15120d; --ink2:#51493c; --rule:#d6cdb8;
  --red:#e4381b; --mark:#f6d64a; --green:#1f6b45; --ochre:#a8680f;
  --serif:"Newsreader", Georgia, "Times New Roman", serif; --sans:"Instrument Sans", system-ui, sans-serif; --mono:"JetBrains Mono", ui-monospace, Menlo, monospace;}

/* ---------- base ---------- */
.stApp, .stApp *:not([data-testid="stIconMaterial"]):not(svg):not(path) {font-family: var(--sans);}
.stApp {background-color: var(--paper); color: var(--ink);
  background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .3  0 0 0 0 .25  0 0 0 0 .15  0 0 0 .07 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>");}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer, [data-testid="stStatusWidget"] {display:none !important;}
header[data-testid="stHeader"] {background:transparent; height:0;}
.block-container {padding-top:1.4rem !important; padding-bottom:3rem; max-width:1240px;}
.muted {color:var(--ink2); font-size:.84rem;}
.mono, .k {font-family:var(--mono) !important; font-size:.68rem; letter-spacing:.09em; text-transform:uppercase; color:var(--ink2);}

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {background:var(--paper2); border-right:1px solid var(--ink);}
[data-testid="stSidebar"] > div:first-child {padding-top:1rem;}
.brand {padding:4px 2px 20px; border-bottom:1px solid var(--ink); margin-bottom:14px;}
.brand .bn {font-family:var(--serif) !important; font-size:1.9rem; font-weight:650; letter-spacing:-.03em; line-height:1; color:var(--ink);}
.brand .bn i {font-weight:400; color:var(--red);}
.brand .bs {font-family:var(--mono) !important; font-size:.62rem; letter-spacing:.1em; text-transform:uppercase; color:var(--ink2); margin-top:8px;}
[data-testid="stPageLink"] a {border-radius:0; padding:8px 10px; color:var(--ink) !important; border-bottom:1px solid var(--rule);}
[data-testid="stPageLink"] a p {font-family:var(--mono) !important; font-size:.78rem; letter-spacing:.04em;}
[data-testid="stPageLink"] a:hover {background:var(--paper);}
[data-testid="stPageLink"] a[aria-current="page"] {background:var(--ink); color:var(--paper) !important;}
[data-testid="stPageLink"] a[aria-current="page"] p {color:var(--paper) !important; font-weight:600;}
.modepill {display:block; font-family:var(--mono) !important; font-size:.66rem; letter-spacing:.03em; line-height:1.5; padding:8px 10px; border:1px solid var(--ink); background:var(--card); color:var(--ink);}
.modepill.test {border-left:5px solid var(--green);} .modepill.sim {border-left:5px solid var(--ink2);}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {color:var(--ink2);}

/* ---------- titles ---------- */
.page-title {font-family:var(--serif) !important; font-size:2.6rem; font-weight:600; letter-spacing:-.03em; line-height:1.05; color:var(--ink); margin:0; padding-top:10px; border-top:4px solid var(--ink);}
.page-sub {color:var(--ink2); font-size:1rem; margin:8px 0 6px; max-width:62ch;}
.rule {height:1px; background:var(--ink); margin:14px 0 20px;}
.topline {display:flex; justify-content:space-between; align-items:center; font-family:var(--mono) !important; font-size:.68rem; letter-spacing:.1em; text-transform:uppercase; color:var(--ink2);}
.mast {border-top:4px solid var(--ink); border-bottom:1px solid var(--ink); padding:18px 0 22px; margin-top:4px;}
.mast h1 {font-family:var(--serif) !important; font-size:4.1rem; font-weight:600; letter-spacing:-.04em; line-height:.98; margin:0 0 14px; color:var(--ink); padding:0;}
.mast h1 em {font-style:italic; font-weight:500; color:var(--red); background:linear-gradient(transparent 62%, var(--mark) 62%, var(--mark) 92%, transparent 92%); padding:0 4px;}
.mast p {font-size:1.05rem; line-height:1.5; color:var(--ink2); max-width:64ch; margin:0;}
.mast p b {color:var(--ink); font-weight:600;}

/* ---------- desk tiles, panels ---------- */
.act, .panel, .kpi {background:var(--card); border:1px solid var(--ink); border-radius:0; box-shadow:none;}
.act {padding:14px 16px 12px; min-height:112px; position:relative; border-left:1px solid var(--ink);}
.act .v {font-family:var(--serif) !important; font-size:3.2rem; font-weight:600; line-height:.95; letter-spacing:-.04em; color:var(--ink);}
.act .l {font-size:.88rem; font-weight:600; color:var(--ink); margin-top:6px;}
.act .h {font-family:var(--mono) !important; font-size:.62rem; letter-spacing:.06em; text-transform:uppercase; color:var(--ink2); margin-top:3px;}
.act::after {content:""; position:absolute; top:12px; right:12px; width:10px; height:10px; background:var(--rule);}
.act.hot {box-shadow:5px 5px 0 var(--red);} .act.hot::after {background:var(--red);}
.act.warm::after {background:var(--ochre);} .act.done::after {background:var(--green);}
.panel {padding:16px 18px;}
.card-title {font-family:var(--mono) !important; font-size:.7rem; font-weight:600; letter-spacing:.1em; text-transform:uppercase; color:var(--ink); padding-bottom:9px; margin-bottom:10px; border-bottom:1px solid var(--ink);}
.fun {display:flex; align-items:center; gap:14px; margin:11px 0; font-size:.88rem;}
.fun .fl {width:180px; color:var(--ink);} .fun .ft {flex:1; height:14px; background:repeating-linear-gradient(90deg, var(--rule) 0 1px, transparent 1px 10px);}
.fun .fb {height:14px; background:var(--ink);} .fun.last .fb {background:var(--red);}
.fun .fv {width:36px; text-align:right; font-family:var(--serif) !important; font-size:1.5rem; font-weight:600; line-height:1;}
.stages {display:block;}
.stage {display:flex; align-items:baseline; gap:8px; padding:5px 0; font-size:.88rem; color:var(--ink2);}
.stage i {flex:1; border-bottom:1px dotted var(--ink2); transform:translateY(-3px); opacity:.6;}
.stage b {font-family:var(--serif) !important; font-size:1.25rem; font-weight:600; color:var(--ink2);}
.stage.on {color:var(--ink); font-weight:600;} .stage.on b {color:var(--red);}

/* ---------- lead entries ---------- */
div[data-testid="stVerticalBlockBorderWrapper"] {border:1px solid var(--ink) !important; border-radius:0 !important; background:var(--card) !important; box-shadow:none; transition:transform .12s, box-shadow .12s;}
div[data-testid="stVerticalBlockBorderWrapper"]:hover {transform:translate(-2px,-2px); box-shadow:6px 6px 0 var(--ink);}
.idx {font-family:var(--mono) !important; font-size:.68rem; letter-spacing:.12em; color:var(--red); font-weight:700;}
.lead-name {font-family:var(--serif) !important; font-size:2rem; font-weight:600; letter-spacing:-.03em; line-height:1.05;}
.lead-name a {color:var(--ink); text-decoration:none; border-bottom:2px solid var(--mark);}
.badge {display:inline-block; font-family:var(--mono) !important; font-size:.62rem; font-weight:700; letter-spacing:.1em; text-transform:uppercase; padding:3px 7px; border:1.5px solid currentColor; border-radius:2px; vertical-align:middle; white-space:nowrap; background:transparent;}
.b-qualify {color:var(--green); transform:rotate(-2deg);} .b-borderline {color:var(--ochre);} .b-skip, .b-parked, .b-no_data {color:var(--ink2);}
.sector {font-family:var(--mono) !important; font-size:.66rem; letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); margin-top:6px;}
.why2 {font-size:.92rem; line-height:1.5; color:var(--ink); margin-top:10px; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden;}
.bignum {font-family:var(--serif) !important; font-size:4.6rem; font-weight:600; letter-spacing:-.05em; line-height:.85; color:var(--ink);}
.bignum small {font-family:var(--mono) !important; font-size:.7rem; font-weight:400; letter-spacing:.04em; color:var(--ink2); margin-left:4px;}
.meter {position:relative; display:flex; height:16px; border:1px solid var(--ink); margin:14px 0 8px; background:var(--card);}
.seg-fit {background:var(--ink);} .seg-need {background:repeating-linear-gradient(135deg, var(--red) 0 3px, transparent 3px 6px);}
.meter .q {position:absolute; top:-7px; bottom:-7px; width:2px; background:var(--ink);}
.meter .ql {position:absolute; top:-21px; font-family:var(--mono) !important; font-size:.58rem; letter-spacing:.08em; color:var(--ink2); transform:translateX(-50%);}
.sq {display:inline-block; width:9px; height:9px; margin-right:5px; vertical-align:baseline;}
.contact-name {font-family:var(--serif) !important; font-size:1.25rem; font-weight:600; letter-spacing:-.01em;}
.chip {display:inline-block; font-family:var(--mono) !important; font-size:.62rem; letter-spacing:.06em; text-transform:uppercase; padding:2px 6px; border:1px solid var(--ink); border-radius:0; background:transparent; color:var(--ink); margin-right:5px;}
.chip.warn {border-color:var(--ochre); color:var(--ochre);} .chip a {color:inherit;}
.dstate {display:inline-block; font-family:var(--mono) !important; font-size:.68rem; font-weight:600; letter-spacing:.04em; padding:5px 9px; border:1px solid var(--ink); background:transparent;}
.dstate.pending {border-color:var(--ochre); color:var(--ochre);} .dstate.ok {border-color:var(--green); color:var(--green);} .dstate.err {border-color:var(--red); color:var(--red);}
.quote {border-left:3px solid var(--red); padding:2px 12px; margin:8px 0; font-family:var(--serif) !important; font-style:italic; font-size:1rem; color:var(--ink);}
.quote .s {font-family:var(--mono) !important; font-style:normal; font-size:.64rem; letter-spacing:.06em; color:var(--ink2); text-transform:uppercase;}
.dot {display:inline-block; width:9px; height:9px; margin-right:5px;}

/* tooltips (unchanged behaviour) */
.tip {position:relative; cursor:help; border-bottom:1px dotted var(--ink2); outline:none;}
.tip .tt {display:none; position:absolute; z-index:9999; top:150%; left:0; width:330px; background:var(--ink); color:var(--paper); border-radius:0; padding:10px 12px; font-size:.78rem; line-height:1.4; box-shadow:5px 5px 0 var(--red); white-space:normal; text-transform:none; letter-spacing:0; font-family:var(--sans) !important;}
.tip:hover .tt, .tip:focus .tt {display:block;}
.tt b {color:#fff;} .tt .r {display:flex; justify-content:space-between; gap:12px; margin-top:6px;}
.tt .sub {color:#b9b2a2; font-size:.72rem; margin-top:1px;} .tt .pts {white-space:nowrap; font-weight:700;} .tt .hd {font-weight:700; margin-bottom:2px;} .tt .miss {color:#8d8678;}

/* ---------- review / drafts / misc ---------- */
.flag {display:inline-block; padding:2px 8px; font-family:var(--mono) !important; font-size:.66rem; letter-spacing:.05em; border:1px solid var(--red); color:var(--red); margin:0 4px 4px 0;}
.hook {background:#fff7d6; border:1px solid var(--ink); padding:9px 12px; font-size:.88rem; color:var(--ink);}
.hook .s {font-family:var(--mono) !important; color:var(--ink2); font-size:.64rem; letter-spacing:.06em; text-transform:uppercase; margin-top:3px;}
.diff-b {background:#f7d4cb; padding:1px 3px;} .diff-a {background:#d3ead9; padding:1px 3px;}
.mail {background:var(--card); border:1px solid var(--ink); padding:12px 16px; font-family:var(--serif) !important; font-size:1.02rem; line-height:1.5; white-space:pre-wrap; color:var(--ink);}
.bar-row {display:flex; align-items:center; gap:10px; font-size:.86rem; margin:5px 0;}
.bar-row .t {flex:1; background:repeating-linear-gradient(90deg, var(--rule) 0 1px, transparent 1px 10px); height:12px;} .bar-row .f {background:var(--ink); height:12px;} .bar-row.alert .f {background:var(--red);}
.empty {text-align:center; padding:44px 20px; color:var(--ink2); background:var(--card); border:1px dashed var(--ink); border-radius:0;}
.empty .big {font-family:var(--serif) !important; font-size:2.4rem;} .empty .t {font-family:var(--serif) !important; font-size:1.3rem; font-weight:600; color:var(--ink); margin-top:4px;}
.foot {font-family:var(--mono) !important; color:var(--ink2); font-size:.64rem; letter-spacing:.08em; text-transform:uppercase; text-align:center; margin-top:40px; padding-top:12px; border-top:1px solid var(--ink);}


[data-testid="stHeaderActionElements"] {display:none !important;}
/* serif display text: beat the global sans rule */
.stApp .mast h1, .stApp .mast h1 span, .stApp .mast h1 em, .stApp .lead-name, .stApp .lead-name a, .stApp .page-title, .stApp .bignum, .stApp .contact-name,
.stApp .act .v, .stApp .fun .fv, .stApp .stage b, .stApp .mail, .stApp .quote, .stApp .brand .bn, .stApp .brand .bn i,
.stApp .empty .big, .stApp .empty .t {font-family: var(--serif) !important;}
.stApp .mono, .stApp .k, .stApp .idx, .stApp .sector, .stApp .badge, .stApp .chip, .stApp .chip a, .stApp .dstate, .stApp .topline,
.stApp .card-title, .stApp .act .h, .stApp .foot, .stApp .brand .bs, .stApp .modepill, .stApp .flag, .stApp .meter .ql, .stApp .bignum small {font-family: var(--mono) !important;}

.stApp [data-testid="stHeadingWithActionElements"] h2 span, .stApp [data-testid="stHeadingWithActionElements"] h3 span,
.stApp [data-testid="stHeadingWithActionElements"] h2, .stApp [data-testid="stHeadingWithActionElements"] h3 {font-family:var(--serif) !important; font-weight:600; letter-spacing:-.02em; color:var(--ink);}
.kpi {padding:14px 16px;} .kpi .v {font-family:var(--serif) !important; font-size:2.8rem; font-weight:600; letter-spacing:-.04em; line-height:1;}
.kpi.s {padding:10px 14px;} .kpi.s .v {font-size:2.1rem;}
.kpi .l {font-family:var(--mono) !important; font-size:.64rem; letter-spacing:.07em; text-transform:uppercase; color:var(--ink2); margin-top:6px;}
.avgline {display:flex; align-items:baseline; gap:12px; margin-top:16px; padding-top:12px; border-top:1px solid var(--ink);}
.avgline .bignum {font-size:3rem;} .avgline span {font-size:.86rem; color:var(--ink2);}


/* ---------- live page ---------- */
.pn {display:inline-block; min-width:22px; height:22px; line-height:22px; text-align:center; background:var(--red); color:#fff; font-family:var(--mono) !important; font-size:.72rem; font-weight:700; margin-right:8px;}
.livepill {display:inline-flex; align-items:center; gap:8px; font-family:var(--mono) !important; font-size:.68rem; letter-spacing:.08em; text-transform:uppercase; border:1px solid var(--ink); padding:5px 10px; background:var(--card);}
.livepill i {width:9px; height:9px; background:var(--green); display:inline-block; animation:pulse 1.4s infinite;}
.livepill.off i {background:var(--ink2); animation:none;} .livepill.bad i {background:var(--red);}
@keyframes pulse {0%,100% {opacity:1} 50% {opacity:.25}}
.tbl {width:100%; border-collapse:collapse; font-size:.84rem;}
.tbl th {font-family:var(--mono) !important; font-size:.62rem; letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); text-align:left; padding:6px 8px 6px 0; border-bottom:1px solid var(--ink); font-weight:600;}
.tbl td {padding:9px 8px 9px 0; border-bottom:1px solid var(--rule); vertical-align:top;}
.tbl a {color:var(--ink); border-bottom:1px solid var(--red); text-decoration:none; margin-right:6px; font-size:.78rem;}
.demo {display:inline-block; font-family:var(--mono) !important; font-size:.58rem; letter-spacing:.08em; text-transform:uppercase; border:1px solid var(--ochre); color:var(--ochre); padding:1px 5px; margin-left:4px;}
.lab {display:inline-block; font-family:var(--mono) !important; font-size:.62rem; font-weight:700; letter-spacing:.07em; text-transform:uppercase; padding:3px 8px; border:1.5px solid currentColor;}
.lab.l-interested {color:var(--green);} .lab.l-needs-more-info {color:#1d5fa8;} .lab.l-hesitant {color:var(--ochre);} .lab.l-not-interested {color:var(--red);}
.lab.l-awaiting-reply, .lab.l-other, .lab.l-out-of-office {color:var(--ink2);} .lab.dim {opacity:.35;}
.conv {border:1px solid var(--ink); background:var(--card); padding:8px 10px; margin-bottom:6px;}
.conv.sel {background:var(--ink); color:var(--paper);} .conv.sel .muted {color:#cfc7b4;} .conv b {font-family:var(--serif) !important; font-size:1.05rem;}
.msg {border:1px solid var(--ink); background:var(--card); padding:9px 12px; margin-bottom:8px; font-size:.88rem; white-space:pre-wrap;}
.msg.in {background:#fff7d6;} .msg .who {font-family:var(--mono) !important; font-size:.62rem; letter-spacing:.07em; text-transform:uppercase; color:var(--ink2); display:flex; justify-content:space-between; margin-bottom:4px;}
.logrow {display:flex; gap:12px; padding:6px 0; border-bottom:1px solid var(--rule); font-size:.84rem;}
.logrow .tm {font-family:var(--mono) !important; font-size:.7rem; color:var(--ink2); width:62px; flex:none; padding-top:2px;}
.logrow.quiet b {color:var(--red);}

.steps {display:flex; gap:0; margin:6px 0 14px; border:1px solid var(--ink); background:var(--card);}
.step {flex:1; padding:10px 12px; border-right:1px solid var(--ink); min-width:0;}
.step:last-child {border-right:0;}
.step .n {font-family:var(--mono) !important; font-size:.6rem; letter-spacing:.08em; text-transform:uppercase; color:var(--ink2);}
.step .t {font-family:var(--serif) !important; font-size:1.05rem; font-weight:600; margin:2px 0;}
.step .d {font-size:.78rem; color:var(--ink2);}
.step.done {background:#e6efe4;} .step.done .n {color:var(--green);}
.step.now {background:#fff4c2; outline:2px solid var(--ink); outline-offset:-2px;} .step.now .n {color:var(--ink);}
.step.todo {opacity:.5;}
.step.now .n::after {content:''; display:inline-block; width:7px; height:7px; background:var(--red); margin-left:6px; animation:pulse 1.2s infinite;}
/* ---------- widgets ---------- */
.stButton button, .stDownloadButton button {border-radius:0; border:1px solid var(--ink); background:var(--card); color:var(--ink); font-family:var(--mono) !important; font-weight:600; font-size:.72rem; letter-spacing:.02em; text-transform:none; transition:background .1s, color .1s, transform .1s, box-shadow .1s;}
.stButton button:hover, .stDownloadButton button:hover {background:var(--ink); color:var(--paper); border-color:var(--ink);}
.stButton button[kind="primary"] {background:var(--ink); color:var(--paper); box-shadow:4px 4px 0 var(--red);}
.stButton button[kind="primary"]:hover {background:var(--red); border-color:var(--red); transform:translate(-1px,-1px); box-shadow:5px 5px 0 var(--ink);}
.stButton button:disabled {opacity:.4;}
.stTabs [data-baseweb="tab"] {font-family:var(--mono) !important; font-size:.74rem; letter-spacing:.07em; text-transform:uppercase; font-weight:600; color:var(--ink2);}
.stTabs [aria-selected="true"] {color:var(--ink);}
.stTabs [data-baseweb="tab-highlight"] {background:var(--red); height:4px; border-radius:0;}
.stTabs [data-baseweb="tab-border"] {background:var(--ink); height:1px;}
[data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="select"] > div, [data-baseweb="textarea"], .stTextArea textarea {border-radius:0 !important; border-color:var(--ink) !important; background:var(--card) !important;}
[data-baseweb="tag"] {border-radius:0 !important; background:var(--ink) !important;} [data-baseweb="tag"] * {color:var(--paper) !important;}
[data-testid="stExpander"] {border:1px solid var(--ink) !important; border-radius:0 !important; background:transparent;}
[data-testid="stExpander"] summary p {font-weight:600;}
[data-testid="stAlert"] {border-radius:0; border:1px solid var(--ink);}
[data-testid="stDataFrame"], [data-testid="stTable"] {border:1px solid var(--ink);}
label p, [data-testid="stWidgetLabel"] p {font-family:var(--mono) !important; font-size:.68rem !important; letter-spacing:.07em; text-transform:uppercase; color:var(--ink2);}
</style>
"""

def apply_css():
    st.markdown(CSS, unsafe_allow_html=True)


def pending_count() -> int:
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM drafts WHERE status='pending'").fetchone()[0]


def _gate():
    """A hosted copy can send email and spend API credits, so it asks for APP_PASSWORD (set it on the server)."""
    import hmac
    import os
    want = os.getenv("APP_PASSWORD", "")
    if not want or st.session_state.get("authed"):
        return
    st.markdown('<div class="page-title">Lead Agent</div><div class="page-sub">Enter the access password.</div>', unsafe_allow_html=True)
    pw = st.text_input("Password", type="password", label_visibility="collapsed", placeholder="Password")
    if pw and hmac.compare_digest(pw, want):
        st.session_state["authed"] = True
        st.rerun()
    elif pw:
        st.error("Wrong password.")
    st.stop()


def shell():
    """Sidebar shared by every page: brand, navigation, send-mode notice."""
    apply_css()
    _gate()
    with st.sidebar:
        st.markdown('<div class="brand"><div class="bn">Lead<i>·</i>Agent</div>'
                    '<div class="bs">Daily briefing for Sprinto<br>Series A–C B2B SaaS</div></div>', unsafe_allow_html=True)
        n = pending_count()
        st.page_link("pages/0_Live.py", label="00  Live demo")
        st.page_link("dashboard.py", label="01  Leads")
        st.page_link("pages/1_Review_drafts.py", label="02  Review drafts" + (f"  [{n}]" if n else ""))
        st.page_link("pages/3_Conversations.py", label="03  Conversations")
        st.page_link("pages/2_Feedback_loop.py", label="04  Feedback loop")
        st.page_link("pages/4_Evals.py", label="05  Evals")
        st.write("")
        if config.EMAIL_MODE == "evaluate":
            st.markdown(f'<span class="modepill test">EVALUATION MODE<br>Approved emails go only to {html.escape(config.EVAL_INBOX_EMAIL or "(not set)")}.</span>', unsafe_allow_html=True)
        elif config.EMAIL_MODE == "test":
            st.markdown('<span class="modepill test">TEST MODE<br>Approved emails go to your own inbox only.</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="modepill sim">SIMULATION MODE<br>Approved emails are saved as files, not sent.</span>', unsafe_allow_html=True)
        st.caption("Nothing is sent without your approval, and never to a prospect.")


def header(title: str, sub: str = ""):
    st.markdown(f'<div class="page-title">{html.escape(title)}</div>' + (f'<div class="page-sub">{html.escape(sub)}</div>' if sub else ""),
                unsafe_allow_html=True)
