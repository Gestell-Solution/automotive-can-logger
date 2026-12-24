#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$SCRIPT_DIR/.dashboard.pid"

stop_pid() {
  local pid="$1"
  if ! kill -0 "$pid" 2>/dev/null; then
    return 0
  fi
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 25); do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
  done
  kill -KILL "$pid" 2>/dev/null || true
  sleep 0.2
}

stopped_any=false

if [[ -f "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$PID" ]] && kill -0 "$PID" 2>/dev/null; then
    echo "Stopping dashboard (PID $PID)..."
    stop_pid "$PID"
    stopped_any=true
  fi
  rm -f "$PID_FILE"
fi

# Also catch any instance started directly without PID file (e.g. `python run.py`)
while IFS= read -r pid; do
  [[ -n "$pid" ]] || continue
  echo "Stopping dashboard process (PID $pid)..."
  stop_pid "$pid"
  stopped_any=true
done < <(pgrep -f "$SCRIPT_DIR/run\.py" || true)

if [[ "$stopped_any" == true ]]; then
  echo "Dashboard stopped."
else
  echo "Dashboard is not running."
fi
