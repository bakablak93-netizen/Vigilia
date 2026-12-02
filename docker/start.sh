#!/bin/bash
# Container entrypoint: runs VIGILIA and the External Antifraud B demo engine side by side.
#
#   External Antifraud B  -> 127.0.0.1:8010 (internal only; the app's connector allows loopback 8010)
#   VIGILIA (API + SPA)   -> 0.0.0.0:$PORT  (Render sets PORT; 8000 when unset)
#
# Both run as children of this script. On SIGTERM/SIGINT both are stopped. If either one exits on its
# own, the other is stopped and the script exits non-zero, so the platform restarts the container
# instead of leaving a half-working deployment.
set -u

PORT="${PORT:-8000}"

cd /app
python -m uvicorn external_antifraud_b.app:app --host 127.0.0.1 --port 8010 --log-level warning &
B_PID=$!

cd /app/backend
python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" &
APP_PID=$!

echo "[start] External Antifraud B pid=$B_PID on 127.0.0.1:8010; VIGILIA pid=$APP_PID on 0.0.0.0:$PORT"

stop_all() {
    kill -TERM "$APP_PID" "$B_PID" 2>/dev/null
    wait "$APP_PID" "$B_PID" 2>/dev/null
}

on_signal() {
    echo "[start] signal received, stopping both processes"
    stop_all
    exit 0
}
trap on_signal TERM INT

# Returns as soon as either process exits.
wait -n "$APP_PID" "$B_PID"
status=$?

if kill -0 "$APP_PID" 2>/dev/null; then exited="External Antifraud B"; else exited="VIGILIA"; fi
echo "[start] $exited exited with status $status; stopping the container" >&2
stop_all
# A service stopping on its own is a failure even with status 0.
if [ "$status" -eq 0 ]; then status=1; fi
exit "$status"
