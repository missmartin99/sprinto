"""One-time Gmail approval (OAuth). No password is shared; Google asks you to approve 'send email' for this app.

  1. Google Cloud console -> create a project -> enable the Gmail API -> OAuth consent screen (External, add yourself as a
     test user) -> Credentials -> Create OAuth client ID -> Desktop app -> download the JSON as credentials.json here.
  2. python -m lead_agent.gmail_auth        (a browser window opens; approve)
  3. Set EMAIL_MODE=test and TEST_INBOX_EMAIL=<an inbox you own> in .env.
credentials.json and gmail_token.json are gitignored. Never commit them.
"""
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.send",
          "https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/calendar.events",       # create the meeting
          "https://www.googleapis.com/auth/calendar.freebusy"]     # check you are free      # readonly: to read replies to our own threads

if __name__ == "__main__":
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    creds = flow.run_local_server(port=0)
    with open("gmail_token.json", "w") as f:
        f.write(creds.to_json())
    print("Saved gmail_token.json. You can now use EMAIL_MODE=test.")
