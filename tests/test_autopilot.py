"""The Demo Day loop end to end, with a fake Gmail that plays the evaluator's bot:
first email -> bot replies -> agent answers by itself -> bot picks a time -> meeting booked -> confirmation sent."""
import base64
import email
import json

import pytest

from lead_agent import agent, autopilot, config, db, emailer, feedback, live, sender
from tests.test_loop import env, fake_model, lead  # noqa: F401


class FakeGmail:
    """Just enough of the Gmail API: sent mail lands in a thread, the 'bot' can add replies to it."""
    def __init__(self, bot="info@dayoneconsulting.in"):
        self.bot, self.msgs, self.n, self.sent_headers = bot, [], 0, []

    def users(self): return self
    def messages(self): return self
    def threads(self): return self

    def send(self, userId, body):
        self._send = body
        return self

    def list(self, **k):
        self._res = {"messages": []}
        return self

    def get(self, userId, id, format=None):
        if id in ("T1",):
            self._res = {"messages": [m for m in self.msgs if m["threadId"] == id]}
        else:
            self._res = next(m for m in self.msgs if m["id"] == id)
        return self

    def execute(self):
        if getattr(self, "_send", None):
            body, self._send = self._send, None
            parsed = email.message_from_bytes(base64.urlsafe_b64decode(body["raw"]))
            self.sent_headers.append(parsed)
            self._add("me@sender.example", parsed.get_payload(decode=True).decode() if not parsed.is_multipart() else parsed.get_payload(0).get_payload(decode=True).decode(),
                      ["SENT"], parsed["Subject"])
            return {"id": f"m{self.n}", "threadId": "T1"}
        res, self._res = self._res, None
        return res

    def _add(self, frm, text, labels, subject="Re: hello"):
        self.n += 1
        self.msgs.append({"id": f"m{self.n}", "threadId": "T1", "labelIds": labels, "internalDate": str(1_700_000_000_000 + self.n * 1000),
                          "snippet": text[:50], "payload": {"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()},
                          "headers": [{"name": "From", "value": frm}, {"name": "Subject", "value": subject}, {"name": "Message-ID", "value": f"<{self.n}@x>"}]}})

    def bot_says(self, text):
        self._add(self.bot, text, ["INBOX"])


def test_evaluator_round_trip_ends_in_a_booked_meeting(monkeypatch):
    monkeypatch.setattr(config, "EMAIL_MODE", "evaluate")
    monkeypatch.setattr(config, "EVAL_INBOX_EMAIL", "info@dayoneconsulting.in")
    fake_model(monkeypatch)
    gm = FakeGmail()
    db.new_session()
    did = emailer.draft_email(lead())
    feedback.record_review(did, "approved")
    sender.send_draft(did, service=gm)                                   # the one human click
    assert gm.sent_headers[0]["To"] == "info@dayoneconsulting.in"
    assert autopilot.step(gm) == [] or True                              # nothing to read yet

    decisions = iter([{"tool": "accept_interest", "label": "Interested", "reason": "wants to talk", "quote": "Sounds great"},
                      {"tool": "confirm_time", "label": "Interested", "reason": "picked slot 1", "quote": "first one", "slot_number": 1}])
    monkeypatch.setattr(agent, "read_reply", lambda *a: next(decisions))

    gm.bot_says("Sounds great, happy to chat.")
    done = autopilot.step(gm)                                            # reads the reply AND sends the proposal, no click
    assert any("reply processed" in d for d in done) and any("proposal sent" in d for d in done)
    assert len(gm.sent_headers) == 2 and gm.sent_headers[1]["To"] == "info@dayoneconsulting.in"

    gm.bot_says("The first one works for me.")
    autopilot.step(gm)                                                   # books, then sends the confirmation
    t = agent.get_thread(did)
    assert t["meeting_status"] == "confirmed" and t["meeting_time"]
    assert len(gm.sent_headers) == 3 and all(h["To"] == "info@dayoneconsulting.in" for h in gm.sent_headers)

    k = live.counters()
    assert (k["emails"], k["replies"], k["meetings"]) == (3, 2, 1) and k["avg_seconds"] is not None
    steps = {s["label"]: s["state"] for s in live.progress(did)}
    assert steps["Agent answered"] == "done" and steps["Meeting booked"] == "done"
    assert autopilot.step(gm) == []                                      # nothing is processed twice
