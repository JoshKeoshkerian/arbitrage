#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_FILE="$ROOT_DIR/logs/arb_loop.pid"
LOG_FILE="$ROOT_DIR/logs/arb_loop.log"
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"

run_loop_cmd() {
  cd "$ROOT_DIR"
  PYTHONPATH=src "$PYTHON_BIN" -m prediction_market_arb.cli run-loop --dedup-window-seconds 900 --diagnostics-limit 5
}

is_running() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE")"
    if [[ -n "$pid" ]] && kill -0 "$pid" >/dev/null 2>&1; then
      return 0
    fi
  fi
  return 1
}

start_loop() {
  mkdir -p "$ROOT_DIR/logs"

  if is_running; then
    echo "Loop already running with PID $(cat "$PID_FILE")"
    exit 0
  fi

  # Clean stale pid file if present.
  rm -f "$PID_FILE"

  nohup bash -lc "$(declare -f run_loop_cmd); run_loop_cmd" >>"$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid" >"$PID_FILE"
  echo "Started loop with PID $pid"
  echo "Log file: $LOG_FILE"
}

stop_loop() {
  if is_running; then
    local pid
    pid="$(cat "$PID_FILE")"
    kill "$pid" >/dev/null 2>&1 || true
    rm -f "$PID_FILE"
    echo "Stopped loop PID $pid"
    return
  fi

  # Fallback for legacy/manual loop runs.
  local pids
  pids="$(pgrep -f "prediction_market_arb.cli run-loop" || true)"
  if [[ -n "$pids" ]]; then
    echo "$pids" | xargs kill >/dev/null 2>&1 || true
    echo "Stopped loop process(es): $pids"
  else
    echo "No running loop found"
  fi
}

status_loop() {
  if is_running; then
    echo "Loop is running with PID $(cat "$PID_FILE")"
  else
    echo "Loop is not running"
  fi
}

logs_loop() {
  mkdir -p "$ROOT_DIR/logs"
  if [[ ! -f "$LOG_FILE" ]]; then
    echo "No log file yet: $LOG_FILE"
    exit 0
  fi
  tail -n 120 "$LOG_FILE"
}

case "${1:-}" in
  start)
    start_loop
    ;;
  stop)
    stop_loop
    ;;
  restart)
    stop_loop
    start_loop
    ;;
  status)
    status_loop
    ;;
  logs)
    logs_loop
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|status|logs}"
    exit 2
    ;;
esac
