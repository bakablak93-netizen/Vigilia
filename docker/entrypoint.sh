#!/bin/sh
# One container for the demo: External Antifraud B (internal only, 127.0.0.1:8010) and the VIGILIA
# backend, which also serves the built app, pitch.html and vendor/ on ${PORT} (5173 by default).
set -e
cd /app
python -m uvicorn external_antifraud_b.app:app --host 127.0.0.1 --port 8010 --log-level warning &
cd /app/backend
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-5173}"
