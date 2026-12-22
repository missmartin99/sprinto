#!/usr/bin/env bash
# Render start script: pull secret files into place, then run the app.
set -e
for f in gmail_token.json credentials.json; do
  [ -f "/etc/secrets/$f" ] && cp "/etc/secrets/$f" "./$f"
done
exec streamlit run dashboard.py --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true
