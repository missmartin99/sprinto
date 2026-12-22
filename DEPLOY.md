# Deploying on Render

1. Render dashboard > New > Blueprint > pick the `missmartin99/sprinto` repo. It reads `render.yaml`.
2. Fill the `sync: false` values: `APP_PASSWORD` (anything; protects the public URL), `OPENAI_API_KEY`, `TAVILY_API_KEY`, `TEST_INBOX_EMAIL`, `EVAL_INBOX_EMAIL`. `HUBSPOT_TOKEN` is optional.
3. Environment > Secret Files: upload `gmail_token.json` (and `credentials.json`). `start.sh` copies them into place. Without them the app still runs in simulate mode but cannot send or read Gmail.
4. Deploy. The first load has an empty database: open *Live demo* and press *Run another qualification pass*.

Notes
- `starter` plan (about $7/month) is needed for the persistent disk and so the autonomous replier is not put to sleep. The free plan sleeps after 15 minutes and loses the database on every restart.
- Calendar: `CALENDAR_MODE=google` needs a token that includes the Calendar scope; leave `local` unless you copy that token.
- Keep `HUNTER_ENABLED=0`. Switch `EMAIL_MODE` to `evaluate` only on Demo Day.
