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
