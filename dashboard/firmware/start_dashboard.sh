#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="$SCRIPT_DIR/.venv/bin/python"
PID_FILE="$SCRIPT_DIR/.dashboard.pid"
LOG_FILE="$SCRIPT_DIR/dashboard.log"
HOST="127.0.0.1"
PORT="8765"
BACKGROUND=false
PASS_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bg|--daemon|-d)
      BACKGROUND=true
      shift
      ;;
    --port)
      PORT="${2:?Missing value for --port}"
      PASS_ARGS+=("$1" "$2")
      shift 2
      ;;
    --host)
      HOST="${2:?Missing value for --host}"
      PASS_ARGS+=("$1" "$2")
      shift 2
      ;;
    -h|--help)
      cat <<EOF
Usage: ./start_dashboard.sh [options]

Options:
  --bg, -d        Run in background and write logs to dashboard.log
  --reload        Enable auto-reload on code changes (dev mode)
  --no-browser    Do not auto-open browser tab
  --no-sim        Start disconnected instead of simulated stream
  --port PORT     HTTP port (default: 8765)
  --host HOST     Bind host (default: 127.0.0.1)
EOF
      exit 0
      ;;
    *)
      PASS_ARGS+=("$1")
      shift
      ;;
  esac
done

if [[ ! -x "$VENV_PY" ]]; then
  echo "Isolated environment not found at $SCRIPT_DIR/.venv" >&2
  echo "Setup: cd $SCRIPT_DIR && python3 -m venv .venv && ./.venv/bin/pip install -r requirements-dev.txt" >&2
  exit 1
fi

is_port_listening() {
  "$VENV_PY" -c "import socket,sys; s=socket.socket(); s.settimeout(0.2); sys.exit(0 if s.connect_ex(('$HOST', int('$PORT'))) == 0 else 1)"
}

if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "Dashboard is already running (PID $OLD_PID) at http://$HOST:$PORT"
    echo "Use ./stop_dashboard.sh to stop it, or ./restart_dashboard.sh to restart."
    exit 0
  fi
  rm -f "$PID_FILE"
fi

if is_port_listening; then
  echo "Port $PORT is already in use on $HOST (http://$HOST:$PORT)."
  echo "Use ./stop_dashboard.sh or ./restart_dashboard.sh, or pass --port <other>."
  exit 1
fi

cd "$SCRIPT_DIR"

if [[ "$BACKGROUND" == true ]]; then
  nohup "$VENV_PY" "$SCRIPT_DIR/run.py" "${PASS_ARGS[@]}" >"$LOG_FILE" 2>&1 &
  NEW_PID=$!
  echo "$NEW_PID" >"$PID_FILE"

  for _ in $(seq 1 30); do
    if ! kill -0 "$NEW_PID" 2>/dev/null; then
      rm -f "$PID_FILE"
      echo "Dashboard failed to start. Check $LOG_FILE:" >&2
      tail -n 20 "$LOG_FILE" >&2 || true
      exit 1
    fi
    if is_port_listening; then
      echo "Dashboard started in background (PID $NEW_PID) -> http://$HOST:$PORT"
      echo "Logs: $LOG_FILE"
      exit 0
    fi
    sleep 0.2
  done

  echo "Dashboard started (PID $NEW_PID), still initializing. Check $LOG_FILE."
  exit 0
fi

CHILD_PID=""
cleanup() {
  rm -f "$PID_FILE"
}
forward_signal() {
  if [[ -n "$CHILD_PID" ]] && kill -0 "$CHILD_PID" 2>/dev/null; then
    kill -TERM "$CHILD_PID" 2>/dev/null || true
    wait "$CHILD_PID" 2>/dev/null || true
  fi
  cleanup
}
trap cleanup EXIT
trap forward_signal INT TERM

"$VENV_PY" "$SCRIPT_DIR/run.py" "${PASS_ARGS[@]}" &
CHILD_PID=$!
echo "$CHILD_PID" >"$PID_FILE"
wait "$CHILD_PID"
