# Deploying on Render

1. Render dashboard > New > Blueprint > pick the `missmartin99/sprinto` repo. It reads `render.yaml`.
2. Fill the `sync: false` values: `OPENAI_API_KEY`, `TAVILY_API_KEY`, and `TEST_INBOX_EMAIL` only if you want a rehearsal mode. `HUBSPOT_TOKEN` is optional.
3. Environment > Secret Files: upload `gmail_token.json` (and `credentials.json`). `start.sh` copies them into place. Without them the app still runs in simulate mode but cannot send or read Gmail.
4. Deploy. The first load has an empty database: open *Live demo* and press *Run another qualification pass*.

Notes (free plan)
- It sleeps after 15 minutes without visits (the first load after that takes about a minute) and the database is wiped on every restart or redeploy, so run a qualification pass after waking it. The autonomous replier only works while the service is awake: open the Live page a few minutes before presenting and keep it open.
- If Render still asks for a card on the Blueprint flow, create a plain Web Service instead (New > Web Service > this repo): build `pip install -r requirements.txt`, start `./start.sh`, instance type Free, and add the same environment variables by hand.
- Calendar: `CALENDAR_MODE=google` needs a token that includes the Calendar scope; leave `local` unless you copy that token.
- `HUNTER_ENABLED=1` plus `HUNTER_API_KEY` gives contacts their email addresses (2 Hunter calls per qualified company). Addresses are only displayed, never written to.

# Deploying on Railway (faster, does not sleep while credit lasts)

1. railway.com > sign in with GitHub > New Project > Deploy from GitHub repo > `missmartin99/sprinto`. It reads `railway.json`.
2. Variables tab (paste each): `NIXPACKS_PYTHON_VERSION=3.12`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `TAVILY_ENABLED=1`, `APIFY_ENABLED=0`, `HUNTER_ENABLED=0`, `MOCK_MODE=0`, `OPENAI_MODEL=gpt-4.1`, `SENDER_NAME=Kelly`, `CALENDAR_MODE=local`, `AUTO_REPLY=1`, `EMAIL_MODE=evaluate`. Do NOT set `APP_PASSWORD` for Demo Day: the judges' link must open without a login.
3. Gmail files: Railway has no secret files. Paste the full text of `gmail_token.json` into a variable `GMAIL_TOKEN_JSON` (and `credentials.json` into `GOOGLE_CREDENTIALS_JSON`).
4. Settings > Networking > Generate Domain.
5. Optional: Settings > Volumes > add one mounted at `/data` and set `DB_PATH=/data/leads.db` so the database survives restarts.
Changing variables restarts the service. Do that before you prepare the demo, never after.

## Demo Day rules (from the instructions)
- The recipient `info@dayoneconsulting.in` is hard-coded in `lead_agent/config.py`; it cannot be changed by an environment variable.
- The URL must open with no login: leave `APP_PASSWORD` unset.
- Form answer for "email your build sends from": the Gmail account behind `gmail_token.json` (checked with the Gmail profile call). The bot only replies to that exact address.
- `start.sh` runs the reply watcher as its own process, so replies are answered even if nobody has the page open.
