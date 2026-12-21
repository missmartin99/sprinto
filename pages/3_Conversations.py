"""After "Send": replies, meeting times, follow-ups. Every outgoing email still waits for your approval."""
import html
import json

import streamlit as st

import ui
from lead_agent import agent, config, db, inbox

st.set_page_config(page_title="Conversations", page_icon="✉", layout="wide")
db.init()
ui.shell()
e = html.escape
ui.header("Conversations", "Replies, meeting times and follow-ups for every email you sent. Nothing goes out without your yes.")
st.write("")

threads = agent.threads()
off = db.clock_offset()
with st.container(border=True):
    c1, c2, c3, c4, c5 = st.columns([3.4, 1.1, 1.1, 1.2, 1.6], vertical_alignment="center")
    c1.markdown(f'**Demo clock:** {agent.local(db.now()):%a %d %b %Y}' + (f' <span class="muted">({off} days ahead)</span>' if off else ""),
                unsafe_allow_html=True)
    step = 1 if c2.button("+1 day", width="stretch") else 3 if c3.button("+3 days", width="stretch") else 0
    reset = c4.button("Reset clock", width="stretch", disabled=not off)
    check = c5.button("Check follow-ups", type="primary", width="stretch")
if step or reset or check:
    if step or reset:
        db.set_clock_offset(0 if reset else off + step)
    with st.spinner("Applying the follow-up rules…"):
        done = agent.tick() if not reset else []
    st.session_state["flash"] = done or (["Nothing is due yet."] if not reset else ["Clock reset."])
    st.rerun()
for line in st.session_state.pop("flash", []):
    st.toast(line)

if config.EMAIL_MODE in ("test", "evaluate"):
    if st.button("📥 Check inbox for replies"):
        try:
            with st.spinner("Reading replies…"):
                st.session_state["flash"] = inbox.sync() or ["No new replies."]
            st.rerun()
        except Exception as err:
            st.error(f"Could not read replies: {err}. If it mentions permissions, run: python -m lead_agent.gmail_auth")

with st.expander("The follow-up rules"):
    st.markdown(f"""
- No reply: follow-ups after {agent.FOLLOWUP_WAIT[0]} and then {agent.FOLLOWUP_WAIT[1]} business days, then the thread closes.
- A follow-up stays in the same thread, is at most {agent.FOLLOWUP_WORDS} words, adds a new verified fact and never says "just bumping".
- Any reply, bounce or opt-out stops follow-ups at once. Opt-out blocks the person permanently.
- Silent after proposed times: one nudge after {agent.NUDGE_WAIT} business days, then it is handed to you.
- At most {agent.MAX_ROUNDS} counter-proposal rounds, then it is handed to you.
- You approve every email. Everything goes to your test inbox only.""")

if not threads:
    st.markdown('<div class="empty"><div class="t">No conversations yet</div>Approve and send a first email on '
                'Review drafts and it appears here.</div>', unsafe_allow_html=True)

if threads:
    st.markdown('<div class="card-title">Days since each email, and what happens next</div>', unsafe_allow_html=True)
    rows = []
    for t in threads:
        label, due = agent.next_step(t)
        total, business = agent.days_since(t["first_sent_at"])
        rows.append({"Company": t["company"], "Contact": t["to_name"], "Reply": t["reply_status"].replace("_", " "),
                     "Days since first email": total, "Business days": business, "Follow-ups sent": t["followups_sent"],
                     "Next step": label, "Due": f"{due:%a %d %b}" if due else "",
                     "In days": max((due - agent.today()).days, 0) if due else None})
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Follow-up waits are counted in business days from your last email.")

LABEL = {"open": "● Open", "booked": "✓ Meeting booked", "handed_off": "⚠ Needs you", "closed": "– Closed"}
for t in threads:
    tid = t["draft_id"]
    pending = agent.messages(tid, "pending")
    head = f"{t['company']} · {t['to_name']} · {LABEL[t['status']]}" + (f" · {len(pending)} to approve" if pending else "")
    with st.expander(head, expanded=bool(pending) or t["status"] == "handed_off" or tid == threads[0]["draft_id"]):
        if t["note"]:
            st.caption(t["note"])
        left, right = st.columns([2, 3])
        slots = [agent.fmt_time(s) for s in json.loads(t["times_proposed"])]
        state = {"reply_status": t["reply_status"], "calendar_checked": bool(t["calendar_checked"]),
                 "times_proposed": slots, "reply_round": t["reply_round"], "meeting_status": t["meeting_status"],
                 "crm_logged": bool(t["crm_logged"]), "followups_sent": t["followups_sent"]}
        left.markdown('<div class="card-title">State object</div>', unsafe_allow_html=True)
        left.json(state)
        left.markdown('<div class="card-title">History</div>', unsafe_allow_html=True)
        left.markdown("".join(f'<div class="muted">{e(x["at"][:10])} · {e(x["text"])}</div>' for x in agent.events(tid))
                      or '<div class="muted">First email sent.</div>', unsafe_allow_html=True)

        with right:
            for m in pending:
                st.markdown(f"**{m['kind'].title()} to approve** · {e(m['subject'])}")
                flags = json.loads(m["flags"] or "[]")
                if flags:
                    st.markdown("".join(f'<span class="flag">⚠ {e(f)}</span>' for f in flags), unsafe_allow_html=True)
                if m["send_error"]:
                    st.error(f"Last send failed: {m['send_error']}. Check your inbox before retrying.")
                body = st.text_area("Email", m["body"], height=220, key=f"m{m['id']}", label_visibility="collapsed")
                a, b, _ = st.columns([1.4, 1, 2])
                if a.button("✓ Approve and send", key=f"a{m['id']}", type="primary"):
                    res = agent.approve_message(m["id"], body)
                    st.session_state["flash"] = [f"{t['company']}: {res['send_status']}"]
                    st.rerun()
                if b.button("Discard", key=f"d{m['id']}"):
                    agent.discard_message(m["id"])
                    st.rerun()
            label, due = agent.next_step(t)
            if due:
                st.markdown(f"**Next:** {label}, {'due now' if due <= agent.today() else f'due {due:%a %d %b}'}")
                s1, s2, s3 = st.columns([1.6, 1, 1.4], vertical_alignment="bottom")
                when = s1.date_input("Send it on", value=due, key=f"w{tid}{due}")
                if s2.button("Schedule", key=f"s{tid}"):
                    try:
                        agent.schedule(tid, when)
                        st.rerun()
                    except ValueError as err:
                        st.warning(str(err))
                if s3.button("Jump to that day", key=f"j{tid}", help="Moves the demo clock for every conversation"):
                    st.session_state["flash"] = agent.jump_to_next_step(tid) or ["Nothing new."]
                    st.rerun()
            st.markdown("**Pretend the prospect replied**")
            cols = st.columns(4)
            for i, (name, text, usable) in enumerate(agent.sample_replies(t)):
                cols[i % 4].button(name, key=f"x{tid}{i}", disabled=not usable, width="stretch",
                                   on_click=lambda k, v: st.session_state.__setitem__(k, v), args=(f"r{tid}", text))
            if t["meeting_status"] != "pending_confirmation":
                st.caption("The time-picking replies unlock once you approve and send proposed times.")
            reply = st.text_area("Reply", key=f"r{tid}", height=90, label_visibility="collapsed",
                                 placeholder="e.g. Sounds interesting, happy to chat  ·  The second time works  ·  "
                                             "Can we do Friday 4pm?  ·  Please stop emailing me")
            a, b, _ = st.columns([1.4, 1, 2])
            if a.button("Process reply", key=f"p{tid}"):
                try:
                    with st.spinner("Reading the reply…"):
                        agent.handle_reply(tid, reply)
                    st.rerun()
                except ValueError as err:
                    st.warning(str(err))
            if t["status"] == "open" and b.button("Email bounced", key=f"b{tid}"):
                agent.mark_bounced(tid)
                st.rerun()
            if st.button("↺ Start this conversation over", key=f"z{tid}",
                         help="Test tool: deletes replies, follow-ups, booking and any opt-out. The first email stays."):
                agent.reset_thread(tid)
                st.rerun()
