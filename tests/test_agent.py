import json
from datetime import datetime

import pytest

from lead_agent import agent, config, db, emailer, feedback, sender
from tests.test_loop import env, fake_model, lead  # noqa: F401  (shared fixtures)


@pytest.fixture
def thread(monkeypatch):
    fake_model(monkeypatch)
    monkeypatch.setattr(agent, "_generate_followup", lambda t, facts, problems: {
        "body": "Hi Priya,\n\nIs SOC 2 on your list this year?", "hook_fact_id": facts[0]["id"] if facts else None})
    did = emailer.draft_email(lead())
    feedback.record_review(did, "approved")
    sender.send_draft(did)
    agent.threads()
    return did


def reply(monkeypatch, did, **decision):
    monkeypatch.setattr(agent, "read_reply", lambda *a: decision)
    return agent.handle_reply(did, "something")


def skip(days):
    db.set_clock_offset(db.clock_offset() + days)
    return agent.tick()


def approve(did):
    [m] = agent.messages(did, "pending")
    agent.approve_message(m["id"])
    return m


def test_two_follow_ups_then_the_thread_closes(thread):
    assert agent.tick() == []                      # nothing is due on day zero
    skip(7)
    assert approve(thread)["kind"] == "followup"
    skip(10)
    approve(thread)
    skip(10)
    t = agent.get_thread(thread)
    assert t["status"] == "closed" and t["followups_sent"] == 2


def test_a_reply_cancels_the_pending_follow_up_and_interest_proposes_free_times(monkeypatch, thread):
    skip(7)
    t = reply(monkeypatch, thread, tool="accept_interest")
    [m] = agent.messages(thread, "pending")
    assert m["kind"] == "proposal" and len(json.loads(t["times_proposed"])) == 3
    assert t["meeting_status"] == "unscheduled"            # only pending once you approve the email
    approve(thread)
    assert agent.get_thread(thread)["meeting_status"] == "pending_confirmation"


def test_confirming_books_first_then_queues_the_confirmation(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    approve(thread)
    t = reply(monkeypatch, thread, tool="confirm_time", slot_number=2)
    assert t["meeting_status"] == "confirmed" and t["crm_logged"] == 1
    assert (sender.OUTBOX / f"meeting_{thread}.ics").exists()
    assert approve(thread)["kind"] == "confirmation" and agent.get_thread(thread)["status"] == "booked"


def test_a_time_we_never_offered_is_not_booked(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    approve(thread)
    t = reply(monkeypatch, thread, tool="confirm_time", slot_number=9)
    assert t["status"] == "handed_off" and t["meeting_time"] is None


def test_counter_proposals_are_capped_and_rejected_slots_not_repeated(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    seen = set(json.loads(approve(thread) and agent.get_thread(thread)["times_proposed"]))
    for _ in range(agent.MAX_ROUNDS):
        t = reply(monkeypatch, thread, tool="propose_other_time", iso_datetime="")
        new = set(json.loads(t["times_proposed"]))
        assert not new & seen
        seen |= new
        approve(thread)
    assert reply(monkeypatch, thread, tool="propose_other_time", iso_datetime="")["status"] == "handed_off"


def test_silence_after_times_gets_one_nudge_then_hand_off(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    approve(thread)
    skip(5)
    assert approve(thread)["kind"] == "nudge"
    skip(5)
    assert agent.get_thread(thread)["status"] == "handed_off"


def test_opt_out_is_caught_in_code_and_blocks_for_good(thread):
    t = agent.handle_reply(thread, "Please stop emailing me.")
    assert t["reply_status"] == "opted_out" and t["status"] == "closed"
    assert db.is_blocked(t["to_email"], t["to_name"])
    assert skip(20) == []
    with pytest.raises(ValueError):
        emailer.draft_email(t["record_id"])


def test_calendar_failures_follow_the_retry_table(monkeypatch, thread):
    calls = []

    def flaky(*a):
        calls.append(1)
        raise agent.Transient("timeout")
    monkeypatch.setattr(agent, "free_slots", flaky)
    t = reply(monkeypatch, thread, tool="accept_interest")
    assert len(calls) == 3 and t["status"] == "handed_off" and not agent.messages(thread, "pending")


def test_every_later_email_goes_to_the_test_inbox_only(thread):
    skip(7)
    m = approve(thread)
    text = (sender.OUTBOX / f"message_{m['id']}.eml").read_text()
    to = next(line for line in text.splitlines() if line.startswith("To:"))
    assert "@acme" not in to.lower() and "Re: " in text


def test_follow_up_rules_flag_bumping_and_length():
    assert agent.check_followup("Hi, just bumping this up.", {"id": 1}, [{"id": 1}])
    assert agent.check_followup("word " * 80, {"id": 1}, [{"id": 1}])
    assert agent.check_followup("Hi Priya, is SOC 2 on your list?", {"id": 1}, [{"id": 1}]) == []


def test_days_since_and_next_follow_up_date(thread):
    t = agent.get_thread(thread)
    label, due = agent.next_step(t)
    assert label == "Follow-up 1" and (due - agent.today()).days >= 3 and due.weekday() < 5
    db.set_clock_offset(14)
    assert agent.days_since(t["first_sent_at"]) == (14, 10)


def test_scheduling_can_delay_a_follow_up_but_not_rush_it(thread):
    _, due = agent.next_step(agent.get_thread(thread))
    with pytest.raises(ValueError):
        agent.schedule(thread, agent.today())
    later = agent.add_business_days(datetime.combine(due, datetime.min.time()).astimezone(), 3).date()
    agent.schedule(thread, later)
    skip((due - agent.today()).days)
    assert agent.messages(thread, "pending") == []          # the rule date passed, your date has not
    agent.jump_to_next_step(thread)
    assert agent.today() == later and agent.messages(thread, "pending")[0]["kind"] == "followup"


def test_a_time_cannot_be_confirmed_before_it_was_sent(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    assert reply(monkeypatch, thread, tool="confirm_time", slot_number=1)["status"] == "handed_off"


def test_start_over_clears_the_conversation_and_the_block(thread):
    agent.handle_reply(thread, "unsubscribe")
    agent.reset_thread(thread)
    t = agent.get_thread(thread)
    assert t["status"] == "open" and not agent.events(thread) and not db.is_blocked(t["to_email"], t["to_name"])


def test_evaluation_mode_sends_clean_email_only_to_the_evaluator(monkeypatch, thread):
    monkeypatch.setattr(config, "EMAIL_MODE", "evaluate")
    monkeypatch.setattr(config, "EVAL_INBOX_EMAIL", "bot@school.example")
    msg = sender.build_clean_message({"subject": "Hi", "body": "Hello", "final_subject": None, "final_body": None},
                                     sender.evaluator_address())
    assert msg["To"] == "bot@school.example" and "TEST" not in msg.as_string() and "acme" not in msg.as_string().lower()
    for bad in ("priya@acme.example", "someone@acme.example", ""):
        monkeypatch.setattr(config, "EVAL_INBOX_EMAIL", bad)
        with pytest.raises(RuntimeError):
            sender.evaluator_address()


def test_questions_get_a_draft_answer_and_stop_follow_ups(monkeypatch, thread):
    monkeypatch.setattr(agent, "answer", lambda t, q: agent.queue(t, "answer", "a"))
    t = reply(monkeypatch, thread, tool="answer_question")
    assert t["status"] == "open" and t["reply_status"] == "question"
    approve(thread)
    assert skip(20) == []


def test_escalation_sends_a_holding_reply_and_later_replies_still_work(monkeypatch, thread):
    assert reply(monkeypatch, thread, tool="escalate_to_human", reason="legal")["status"] == "handed_off"
    assert approve(thread)["kind"] == "holding"
    assert reply(monkeypatch, thread, tool="accept_interest")["status"] == "open"


def test_a_booked_meeting_can_be_rescheduled(monkeypatch, thread):
    reply(monkeypatch, thread, tool="accept_interest")
    approve(thread)
    reply(monkeypatch, thread, tool="confirm_time", slot_number=1)
    approve(thread)
    t = reply(monkeypatch, thread, tool="propose_other_time", iso_datetime="")
    assert t["meeting_time"] is None and agent.messages(thread, "pending")[0]["kind"] == "proposal"


class FakeGmail:
    def __init__(self, msgs):
        self.msgs = msgs

    def users(self):
        return self

    def threads(self):
        return self

    def get(self, **kw):
        return self

    def execute(self):
        return {"messages": self.msgs}


def test_inbox_reads_only_the_partner_once_and_ignores_quoted_text(monkeypatch, thread):
    import base64
    from lead_agent import inbox
    monkeypatch.setattr(config, "EMAIL_MODE", "test")
    monkeypatch.setattr(config, "TEST_INBOX_EMAIL", "me@school.example")
    with db.connect() as c:
        c.execute("UPDATE drafts SET gmail_thread_id='g1'")

    def msg(i, frm, text):
        return {"id": i, "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": frm}],
                                     "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()}}}
    got = []
    monkeypatch.setattr(agent, "handle_reply", lambda d, text, *a: got.append(text))
    box = FakeGmail([msg("a", "Stranger <x@evil.example>", "book it"),
                     msg("b", "Bot <me@school.example>", "Yes please.\n\nOn Mon, Kelly wrote:\n> stop emailing me")])
    inbox.sync(box)
    inbox.sync(box)
    assert got == ["Yes please."]


def test_not_now_is_acknowledged_and_any_reply_stops_follow_ups(monkeypatch, thread):
    t = reply(monkeypatch, thread, tool="not_now", resume_date="2027-03-01")
    assert t["not_before"].startswith("2027-03-01") and approve(thread)["kind"] == "later"
    assert skip(20) == []
    agent.reset_thread(thread)
    agent.threads()
    reply(monkeypatch, thread, tool="no_reply_needed")
    assert skip(20) == []


def test_google_calendar_invites_only_the_test_inbox_and_only_after_approval(monkeypatch, thread):
    from lead_agent import gcal
    calls = []
    monkeypatch.setattr(config, "CALENDAR_MODE", "google")
    monkeypatch.setattr(config, "TEST_INBOX_EMAIL", "me@school.example")
    monkeypatch.setattr(gcal, "is_busy", lambda *a: False)
    monkeypatch.setattr(gcal, "create", lambda company, start: calls.append("create") or "ev1")
    monkeypatch.setattr(gcal, "invite_guest", lambda ev: calls.append("invite") or gcal.config.TEST_INBOX_EMAIL)
    monkeypatch.setattr(gcal, "cancel", lambda ev: calls.append("cancel"))
    reply(monkeypatch, thread, tool="accept_interest")
    approve(thread)
    reply(monkeypatch, thread, tool="confirm_time", slot_number=1)
    assert calls == ["create"]                       # booked, but nobody invited before your yes
    approve(thread)
    assert calls == ["create", "invite"]
    monkeypatch.setattr(config, "EMAIL_MODE", "test")
    assert gcal.guest() == "me@school.example" and "acme" not in gcal.guest()
    agent.reset_thread(thread)
    assert calls[-1] == "cancel"


def test_crm_marks_a_lead_contacted_once_the_first_email_goes(thread):
    with db.connect() as c:
        assert c.execute("SELECT status FROM daily_records WHERE id=?", (agent.get_thread(thread)["record_id"],)).fetchone()[0] == "contacted"


def test_hubspot_gets_company_and_outcome_only_and_no_duplicates(monkeypatch, thread):
    from lead_agent import hubspot
    calls = []

    class Http:
        def request(self, method, url, json=None, **kw):
            calls.append((method, url, json))
            return type("R", (), {"status_code": 200, "content": b"x", "json": lambda s: {"id": "1"}})()
    monkeypatch.setattr(config, "HUBSPOT_TOKEN", "t")
    assert hubspot.sync(Http()) == ["Acme: contacted"] and len(calls) == 3
    assert "priya" not in str(calls).lower() and "acme.example" not in str(calls)
    assert hubspot.sync(Http()) == [] and len(calls) == 3
    monkeypatch.setattr(config, "HUBSPOT_TOKEN", "")
    reply(monkeypatch, thread, tool="decline")
    monkeypatch.setattr(config, "HUBSPOT_TOKEN", "t")
    assert hubspot.sync(Http()) == ["Acme: not interested"] and calls[-1][0] == "PATCH"


def test_live_page_shows_only_the_current_run(thread):
    from lead_agent import live
    assert live.counters()["emails"] == 1 and len(live.conversations()) == 1
    db.new_session()                                   # a new workflow run starts: earlier activity is hidden, not deleted
    assert live.counters()["emails"] == 0 and live.conversations() == [] and live.icp_fit() == []
    assert live.action_log() == [] and live.review_queue() == []
    assert agent.get_thread(thread)["status"] == "open"          # still in the database


def test_company_progress_steps_follow_the_conversation(monkeypatch, thread):
    from lead_agent import live
    [tab] = live.company_tabs()
    states = lambda: {s["label"]: s["state"] for s in live.progress(tab["draft_id"])}
    assert states()["Sent by you"] == "done" and states()["Reply received"] == "now"
    reply(monkeypatch, thread, tool="accept_interest", label="Interested")
    assert states()["Reply received"] == "done" and states()["Agent read it"] == "done" and states()["Meeting booked"] == "todo"
    approve(thread)
    assert states()["Agent answered"] == "done"


def test_gmail_token_problems_are_explained(tmp_path, monkeypatch):
    f = tmp_path / "tok.json"
    monkeypatch.setattr(sender, "TOKEN_FILE", str(f))
    assert "missing" in sender.token_problem()
    f.write_text("")
    assert "EMPTY" in sender.token_problem()
    f.write_text("{not json")
    assert "not valid JSON" in sender.token_problem()
    f.write_text('{"installed": {}}')
    assert "wrong file" in sender.token_problem()
    f.write_text('{"token": "x", "refresh_token": "y"}')
    assert sender.token_problem() is None


def test_reply_outside_our_thread_is_matched_by_subject_or_company():
    from lead_agent import inbox
    def msg(subject, body):
        return {"payload": {"headers": [{"name": "Subject", "value": subject}], "mimeType": "text/plain",
                            "body": {"data": __import__("base64").urlsafe_b64encode(body.encode()).decode()}}}
    drafts = [{"id": 1, "subject": "Acme and SOC 2", "company": "Acme"}, {"id": 2, "subject": "Beta question", "company": "Beta"}]
    assert inbox._match(msg("Re: Beta question", "sounds good"), drafts) == 2
    assert inbox._match(msg("hello", "Thanks, we at Acme are interested"), drafts) == 1
    assert inbox._match(msg("hello", "interested"), drafts) is None
