# Deploying on Render

1. Render dashboard > New > Blueprint > pick the `missmartin99/sprinto` repo. It reads `render.yaml`.
2. Fill the `sync: false` values: `APP_PASSWORD` (anything; protects the public URL), `OPENAI_API_KEY`, `TAVILY_API_KEY`, `TEST_INBOX_EMAIL`, `EVAL_INBOX_EMAIL`. `HUBSPOT_TOKEN` is optional.
3. Environment > Secret Files: upload `gmail_token.json` (and `credentials.json`). `start.sh` copies them into place. Without them the app still runs in simulate mode but cannot send or read Gmail.
4. Deploy. The first load has an empty database: open *Live demo* and press *Run another qualification pass*.

Notes (free plan)
- It sleeps after 15 minutes without visits (the first load after that takes about a minute) and the database is wiped on every restart or redeploy, so run a qualification pass after waking it. The autonomous replier only works while the service is awake: open the Live page a few minutes before presenting and keep it open.
- If Render still asks for a card on the Blueprint flow, create a plain Web Service instead (New > Web Service > this repo): build `pip install -r requirements.txt`, start `./start.sh`, instance type Free, and add the same environment variables by hand.
- Calendar: `CALENDAR_MODE=google` needs a token that includes the Calendar scope; leave `local` unless you copy that token.
- Keep `HUNTER_ENABLED=0`. Switch `EMAIL_MODE` to `evaluate` only on Demo Day.

# Deploying on Railway (faster, does not sleep while credit lasts)

1. railway.com > sign in with GitHub > New Project > Deploy from GitHub repo > `missmartin99/sprinto`. It reads `railway.json`.
2. Variables tab (paste each): `NIXPACKS_PYTHON_VERSION=3.12`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `TAVILY_ENABLED=1`, `APIFY_ENABLED=0`, `HUNTER_ENABLED=0`, `MOCK_MODE=0`, `OPENAI_MODEL=gpt-4.1`, `SENDER_NAME=Kelly`, `CALENDAR_MODE=local`, `AUTO_REPLY=1`, `APP_PASSWORD`, `EMAIL_MODE=test`, `TEST_INBOX_EMAIL`, `EVAL_INBOX_EMAIL`.
3. Gmail files: Railway has no secret files. Paste the full text of `gmail_token.json` into a variable `GMAIL_TOKEN_JSON` (and `credentials.json` into `GOOGLE_CREDENTIALS_JSON`).
4. Settings > Networking > Generate Domain.
5. Optional: Settings > Volumes > add one mounted at `/data` and set `DB_PATH=/data/leads.db` so the database survives restarts.
Changing variables restarts the service. Do that before you prepare the demo, never after.
