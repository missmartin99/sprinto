"""The human gate: approve, edit or reject each draft. Only approved drafts are sent, and only to the test inbox."""
import difflib
import html
import json

import streamlit as st

from lead_agent import config, db, emailer, feedback, sender
import ui

st.set_page_config(page_title="Review drafts", page_icon="✉", layout="wide")
db.init()
e = html.escape

ui.shell()
ui.header("Review drafts", "Read each email, fix what is off, then approve or reject. Nothing is sent without your yes.")
st.write("")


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
    if st.button("↻ New practice round", help="Fresh drafts for your leads, written with your feedback so far. Never sent."):
        try:
            with st.spinner("Drafting a round…"):
                n = len(emailer.practice_round())
            st.session_state["flash"] = f"Practice round ready: {n} drafts."
            st.rerun()
        except ValueError as err:
            st.warning(str(err))
    todo = rows("d.status='pending'")
    if not todo:
        st.info("No drafts waiting. Draft emails for qualified leads from the **Leads** page (sidebar button), "
                "or run `python main.py draft`.")
    st.caption("Review everything for now. Fewer edits later does not mean better emails: keep reviewing a sample even when it looks good.")
    for d in todo:
        did = d["id"]
        with st.container(border=True):
            left, right = st.columns([2, 3])
            if d["practice"]:
                st.markdown(f'<span class="dstate pending">Practice, round {d["round"]}: reviewed and scored, never sent</span>',
                            unsafe_allow_html=True)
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
            ids = json.loads(d["retrieved_ids"] or "[]")
            if ids:
                with db.connect() as c:
                    used = [dict(x) for x in c.execute(f"SELECT * FROM corrections WHERE id IN ({','.join('?' * len(ids))})", ids)]
                left.caption("Written using your earlier feedback:  \n" + "  \n".join(f"• {feedback.lesson(x)}" for x in used))
            else:
                left.caption("No earlier feedback applied to this draft.")

            subj = right.text_input("Subject", d["subject"], key=f"sub{did}")
            body = right.text_area("Body", d["body"], height=290, key=f"body{did}")
            changed = (subj.strip(), body.strip()) != (d["subject"].strip(), d["body"].strip())
            why = right.multiselect("Why? (required if you edit or reject)", feedback.WHY_TAGS, key=f"why{did}")
            note = right.text_input("Note (optional, but it makes the correction much more useful)", key=f"note{did}")
            b1, b2, b3 = right.columns([2, 1, 2])
            act, redraft = None, False
            send_word = "" if d["practice"] else " and send"
            if b1.button(("✓ Approve my edit" if changed else "✓ Approve") + send_word, type="primary", key=f"ok{did}"):
                act = "edited" if changed else "approved"
            if b2.button("✕ Reject", key=f"no{did}"):
                act = "rejected"
            if b3.button("↻ Reject and redraft", key=f"re{did}", help="Saves your reason as a correction and writes a new draft with it"):
                act, redraft = "rejected", True
            if act:
                try:
                    feedback.record_review(did, act, subj, body, why, note)
                    if act != "rejected":
                        res = sender.send_draft(did)
                        st.session_state["flash"] = (f"{d['company']}: {res['send_status']}"
                                                     + (f" ({res['error']})" if res.get("error") else ""))
                    elif redraft:
                        with st.spinner("Writing a new draft with your feedback…"):
                            emailer.draft_email(d["record_id"], practice=bool(d["practice"]))
                        st.session_state["flash"] = f"{d['company']}: new draft ready."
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
