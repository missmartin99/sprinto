"""Google Calendar booking (CALENDAR_MODE=google).

The event is created on YOUR calendar with no guests, so booking sends nothing. When you approve the confirmation
email, the one guest added is the address your email goes to (test inbox or evaluator). Never a prospect.
"""
import uuid
from datetime import datetime, timedelta

from . import config, sender

MINUTES = 20


def enabled() -> bool:
    return config.CALENDAR_MODE == "google"


def _service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    return build("calendar", "v3", credentials=Credentials.from_authorized_user_file(sender.TOKEN_FILE), cache_discovery=False)


def guest() -> str:
    if config.EMAIL_MODE == "evaluate":
        return sender.evaluator_address()
    return config.TEST_INBOX_EMAIL if config.EMAIL_MODE == "test" else ""


def is_busy(start: datetime, service=None) -> bool:
    body = {"timeMin": start.isoformat(), "timeMax": (start + timedelta(minutes=MINUTES)).isoformat(), "items": [{"id": "primary"}]}
    return bool((service or _service()).freebusy().query(body=body).execute()["calendars"]["primary"]["busy"])


def create(company: str, start: datetime, service=None) -> str:
    """Put the meeting on your calendar with a Meet link and no guests. Returns the event id."""
    body = {"summary": f"Intro call with {company} (test)",
            "start": {"dateTime": start.isoformat(), "timeZone": config.TIMEZONE},
            "end": {"dateTime": (start + timedelta(minutes=MINUTES)).isoformat(), "timeZone": config.TIMEZONE},
            "conferenceData": {"createRequest": {"requestId": uuid.uuid4().hex}}}
    return (service or _service()).events().insert(calendarId="primary", body=body, conferenceDataVersion=1,
                                                   sendUpdates="none").execute()["id"]


def invite_guest(event_id: str, service=None) -> str:
    who = guest()
    if who:
        (service or _service()).events().patch(calendarId="primary", eventId=event_id,
                                               body={"attendees": [{"email": who}]}, sendUpdates="all").execute()
    return who


def cancel(event_id: str, service=None) -> None:
    (service or _service()).events().delete(calendarId="primary", eventId=event_id, sendUpdates="all").execute()
