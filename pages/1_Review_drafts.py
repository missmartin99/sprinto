"""The human gate: approve, edit or reject each draft. Only approved drafts are sent, and only to the test inbox."""
import difflib
import html
import json

import streamlit as st

from lead_agent import config, db, feedback, sender
from ui import apply_css

st.set_page_config(page_title="Review drafts", page_icon="✉", layout="wide")
db.init()
apply_css()
e = html.escape

with st.sidebar:
    st.markdown("### ✉ Review drafts")
    st.caption("Nothing is sent without a yes.")
    mode = config.EMAIL_MODE
    st.markdown(f'**Send mode:** `{mode}`' + ("  \nWrites .eml files to `outbox/`. Nothing leaves this computer." if mode != "test"
                else f"  \nSends to your test inbox only (`{e(config.TEST_INBOX_EMAIL or 'not set')}`)."))
    st.caption("There is no live mode: emails can never reach a prospect from here.")

st.title("Review drafts")


def rows(where: str):
    with db.connect() as c:
        return [dict(r) for r in c.execute(f"""SELECT d.*, c.name AS company, r.score, c.funding_stage
                FROM drafts d JOIN daily_records r ON r.id=d.record_id JOIN companies c ON c.id=r.company_id
                WHERE {where} ORDER BY d.id""")]


def show_diff(before: str, after: str):
    sm = difflib.SequenceMatcher(None, before.split(), after.split())
    b, a = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        bt, at = " ".join(before.split()[i1:i2]), " ".join(after.split()[j1:j2])
        if tag == "equal":
            b.append(e(bt)); a.append(e(at))
        else:
            if bt: b.append(f'<span class="diff-b">{e(bt)}</span>')
            if at: a.append(f'<span class="diff-a">{e(at)}</span>')
    c1, c2 = st.columns(2)
    c1.markdown(f'<div class="muted">System drafted</div><div class="mail">{" ".join(b)}</div>', unsafe_allow_html=True)
    c2.markdown(f'<div class="muted">You sent</div><div class="mail">{" ".join(a)}</div>', unsafe_allow_html=True)


n_pending = len(rows("d.status='pending'"))
pending, done = st.tabs([f"To review ({n_pending})", "Reviewed"])

with pending:
    todo = rows("d.status='pending'")
    if not todo:
        st.info("No drafts waiting. Draft emails for qualified leads from the **Leads** page (sidebar button), "
                "or run `python main.py draft`.")
    st.caption("Review everything for now. Fewer edits later does not mean better emails: keep reviewing a sample even when it looks good.")
    for d in todo:
        did = d["id"]
        with st.container(border=True):
            left, right = st.columns([2, 3])
            weak = (d["to_tier"] or "").startswith(("CTO", "CEO"))
            left.markdown(
                f'<span class="lead-name">{e(d["company"])}</span> <span class="muted">· {e(d["funding_stage"] or "")} · score {d["score"]}</span>'
                f'<div style="margin-top:8px"><span class="contact-name">{e(d["to_name"] or "")}</span>'
                f'<div class="muted">{e(d["to_role"] or "")}</div><span class="chip{" warn" if weak else ""}">{e(d["to_tier"] or "")}</span>'
                f'<div class="muted" style="margin-top:4px">{e(d["to_email"] or "no email yet")}</div></div>', unsafe_allow_html=True)
            left.markdown(f'<div class="muted" style="margin:10px 0 4px">Hook evidence (verbatim, from our data)</div>'
                          f'<div class="hook">“{e((d["hook_quote"] or "none")[:300])}”<div class="s">{e(d["hook_source"] or "")}</div></div>',
                          unsafe_allow_html=True)
            flags = json.loads(d["flags"] or "[]")
            if flags:
                left.markdown("".join(f'<span class="flag">⚠ {e(f)}</span>' for f in flags), unsafe_allow_html=True)
            n_ret = len(json.loads(d["retrieved_ids"] or "[]"))
            left.caption(f"Used {n_ret} past correction(s) from similar situations." if n_ret else "No similar past corrections yet.")

            subj = right.text_input("Subject", d["subject"], key=f"sub{did}")
            body = right.text_area("Body", d["body"], height=290, key=f"body{did}")
            changed = (subj.strip(), body.strip()) != (d["subject"].strip(), d["body"].strip())
            why = right.multiselect("Why? (required if you edit or reject)", feedback.WHY_TAGS, key=f"why{did}")
            note = right.text_input("Note (optional, but it makes the correction much more useful)", key=f"note{did}")
            b1, b2, _ = right.columns([2, 1, 2])
            act = None
            if b1.button("✓ Approve my edit and send" if changed else "✓ Approve and send", type="primary", key=f"ok{did}"):
                act = "edited" if changed else "approved"
            if b2.button("✕ Reject", key=f"no{did}"):
                act = "rejected"
            if act:
                try:
                    feedback.record_review(did, act, subj, body, why, note)
                    if act != "rejected":
                        res = sender.send_draft(did)
                        st.session_state["flash"] = (f"{d['company']}: {res['send_status']}"
                                                     + (f" ({res['error']})" if res.get("error") else ""))
                    else:
                        st.session_state["flash"] = f"{d['company']}: rejected. The correction is saved."
                    st.rerun()
                except ValueError as err:
                    right.error(str(err))
    if "flash" in st.session_state:
        st.toast(st.session_state.pop("flash"))

with done:
    hist = rows("d.status != 'pending'")
    if not hist:
        st.caption("Nothing reviewed yet.")
    for d in reversed(hist):
        label = {"approved": "✓ approved untouched", "edited": "✎ edited", "rejected": "✕ rejected"}[d["status"]]
        with st.expander(f"{d['company']} · {label} · disagreement {d['disagreement']:.0f} · send: {d['send_status'] or 'n/a'}"):
            if d["status"] == "edited":
                show_diff(d["subject"] + "\n\n" + d["body"], (d["final_subject"] or "") + "\n\n" + (d["final_body"] or ""))
            else:
                st.markdown(f'<div class="mail">{e(d["subject"])}\n\n{e(d["body"])}</div>', unsafe_allow_html=True)
            if d["status"] != "approved":
                st.caption(f"Why: {', '.join(json.loads(d['why_tags'] or '[]'))} {d['why_note'] or ''}")
            if d["send_error"]:
                st.error(d["send_error"])
