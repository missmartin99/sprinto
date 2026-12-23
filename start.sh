#!/usr/bin/env bash
# Hosted start script (Render, Railway). Puts the Gmail files in place, then runs the app.
# Render: upload them as Secret Files. Railway has no secret files, so paste the file contents into the
# variables GMAIL_TOKEN_JSON and GOOGLE_CREDENTIALS_JSON instead.
set -e
for f in gmail_token.json credentials.json; do
  [ -f "/etc/secrets/$f" ] && cp "/etc/secrets/$f" "./$f"
done
[ -n "$GMAIL_TOKEN_JSON" ] && printf '%s' "$GMAIL_TOKEN_JSON" > gmail_token.json
[ -n "$GOOGLE_CREDENTIALS_JSON" ] && printf '%s' "$GOOGLE_CREDENTIALS_JSON" > credentials.json
# the reply watcher runs as its own process, so it works whether or not anyone has the page open
WORKER_PROCESS=1 python -m lead_agent.autopilot &
export WORKER_PROCESS=1
exec streamlit run dashboard.py --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true
