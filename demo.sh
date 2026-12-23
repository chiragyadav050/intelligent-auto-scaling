#!/usr/bin/env bash
# ============================================================================
#  demo.sh — One-command launcher for the Intelligent Auto-Scaling project.
#
#  Usage:
#    ./demo.sh              start everything (default — use this for the demo)
#    ./demo.sh start        same as above
#    ./demo.sh stop         stop the running server
#    ./demo.sh restart      stop + start
#    ./demo.sh reset        wipe the demo db + reseed with fresh data
#    ./demo.sh status       show server status + database stats
#    ./demo.sh logs         tail the Flask server log
#    ./demo.sh open         open the dashboard in your browser
#    ./demo.sh help         this message
# ============================================================================
set -euo pipefail

# ----- Configuration --------------------------------------------------------
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
PYTHON_BIN="$VENV_DIR/bin/python"
DB_PATH="$PROJECT_DIR/instance/dashboard.db"
LOG_FILE="$PROJECT_DIR/instance/demo-server.log"
PID_FILE="$PROJECT_DIR/instance/demo-server.pid"
PORT="${DEMO_PORT:-5050}"
URL="http://127.0.0.1:$PORT"

# ----- Output helpers -------------------------------------------------------
if [[ -t 1 ]]; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_DIM=$'\033[2m'
  C_RED=$'\033[31m'
  C_GREEN=$'\033[32m'
  C_YELLOW=$'\033[33m'
  C_BLUE=$'\033[34m'
  C_CYAN=$'\033[36m'
else
  C_RESET="" C_BOLD="" C_DIM="" C_RED="" C_GREEN="" C_YELLOW="" C_BLUE="" C_CYAN=""
fi

say()    { printf "%s %s\n" "${C_CYAN}::${C_RESET}" "$*"; }
ok()     { printf "%s %s\n" "${C_GREEN}✓${C_RESET}" "$*"; }
warn()   { printf "%s %s\n" "${C_YELLOW}!${C_RESET}" "$*"; }
err()    { printf "%s %s\n" "${C_RED}✗${C_RESET}" "$*" >&2; }
heading() { printf "\n%s%s%s\n" "${C_BOLD}${C_BLUE}" "$*" "${C_RESET}"; }

# ----- Prerequisite checks --------------------------------------------------
check_prereqs() {
  heading "Checking prerequisites"
  if [[ ! -d "$VENV_DIR" ]]; then
    warn "Virtual environment not found at $VENV_DIR"
    say "Creating it now…"
    python3.12 -m venv "$VENV_DIR" 2>/dev/null || python3 -m venv "$VENV_DIR"
    ok "Virtual environment created"
  fi

  if [[ ! -x "$PYTHON_BIN" ]]; then
    err "Python interpreter missing at $PYTHON_BIN"
    exit 1
  fi
  ok "Python: $("$PYTHON_BIN" --version)"

  # Quick check for pytest (proxy for "deps installed").
  if ! "$PYTHON_BIN" -c "import pytest, flask, apscheduler" >/dev/null 2>&1; then
    warn "Some dependencies missing — installing now (this may take 2-3 minutes)…"
    "$PYTHON_BIN" -m pip install --quiet --upgrade pip
    "$PYTHON_BIN" -m pip install --quiet -r "$PROJECT_DIR/requirements/requirements.txt"
    "$PYTHON_BIN" -m pip install --quiet -r "$PROJECT_DIR/requirements/requirements-autoscaler.txt"
    "$PYTHON_BIN" -m pip install --quiet -r "$PROJECT_DIR/requirements/requirements-dev.txt"
    ok "Dependencies installed"
  else
    ok "Dependencies present (pytest, flask, apscheduler)"
  fi
}

# ----- Server lifecycle -----------------------------------------------------
server_pid_alive() {
  local pids
  pids=$(lsof -ti:"$PORT" 2>/dev/null || true)
  [[ -n "$pids" ]] && echo "$pids"
}

stop_server() {
  heading "Stopping demo server"
  local pids
  pids=$(server_pid_alive || true)
  if [[ -z "$pids" ]]; then
    say "No server running on port $PORT."
    rm -f "$PID_FILE"
    return 0
  fi
  echo "$pids" | xargs -r kill 2>/dev/null || true
  sleep 1
  pids=$(server_pid_alive || true)
  if [[ -n "$pids" ]]; then
    warn "Server didn't exit cleanly, sending SIGKILL"
    echo "$pids" | xargs -r kill -9 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  ok "Server stopped"
}

ensure_db() {
  if [[ ! -f "$DB_PATH" ]]; then
    say "Initialising dashboard database at $DB_PATH"
    mkdir -p "$(dirname "$DB_PATH")"
    "$PYTHON_BIN" -m dashboard --db "$DB_PATH" init-db >/dev/null
    ok "Database created"
  fi
}

_count_table() {
  # _count_table <table>  → prints row count, or 0 on any error
  local table="$1"
  DB_PATH="$DB_PATH" TABLE="$table" "$PYTHON_BIN" - <<'PYEOF' 2>/dev/null || echo 0
import os, sqlite3
try:
    c = sqlite3.connect(os.environ["DB_PATH"])
    print(c.execute(f"SELECT COUNT(*) FROM {os.environ['TABLE']}").fetchone()[0])
except Exception:
    print(0)
PYEOF
}

seed_demo_data() {
  heading "Seeding demo data"
  local n_runs
  n_runs=$(_count_table runs)

  if [[ "$n_runs" -lt 2 ]]; then
    say "Database has only $n_runs runs — running a fresh test cycle…"
    "$PYTHON_BIN" -m dashboard --db "$DB_PATH" run --trigger cli 2>&1 | tail -2
    ok "Test run complete"
  else
    ok "Database already has $n_runs runs"
  fi

  local n_evals
  n_evals=$(_count_table model_evaluations)

  if [[ "$n_evals" -lt 1 && -f "$PROJECT_DIR/reports/evaluation_report.json" ]]; then
    say "No model evaluation in db — ingesting reports/evaluation_report.json…"
    "$PYTHON_BIN" -m dashboard --db "$DB_PATH" ingest-eval >/dev/null
    ok "Model evaluation ingested"
  else
    ok "$n_evals model evaluation(s) already in db"
  fi
}

start_server() {
  heading "Starting demo server"
  local existing
  existing=$(server_pid_alive || true)
  if [[ -n "$existing" ]]; then
    warn "Port $PORT already in use by PID(s): $existing"
    say "Run './demo.sh restart' if you want to relaunch."
    return 0
  fi

  mkdir -p "$(dirname "$LOG_FILE")"
  : > "$LOG_FILE"

  say "Launching Flask + dashboard on $URL …"
  (
    cd "$PROJECT_DIR"
    DASHBOARD_DB_PATH="$DB_PATH" \
    DASHBOARD_QUEUE_AUTOSTART=true \
    APP_ENV=development \
    nohup "$PYTHON_BIN" -m flask --app wsgi:app run \
        --host 127.0.0.1 --port "$PORT" --no-reload \
        >>"$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
  )

  # Wait for the health endpoint to respond.
  local tries=0
  while ! curl -sf "$URL/health" >/dev/null 2>&1; do
    sleep 1
    tries=$((tries + 1))
    if [[ $tries -gt 25 ]]; then
      err "Server did not become reachable in 25 seconds — check $LOG_FILE"
      tail -20 "$LOG_FILE" | sed 's/^/    /'
      exit 1
    fi
  done
  ok "Server is live at $URL"
}

open_browser() {
  if command -v open >/dev/null 2>&1; then
    open "$URL/dashboard/" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL/dashboard/" >/dev/null 2>&1 || true
  elif command -v start >/dev/null 2>&1; then
    start "$URL/dashboard/" >/dev/null 2>&1 || true
  else
    warn "Could not detect a browser-launch command; open $URL/dashboard/ manually."
  fi
}

reset_db() {
  heading "Resetting demo data"
  stop_server
  if [[ -f "$DB_PATH" ]]; then
    rm -f "$DB_PATH" "$DB_PATH-journal" "$DB_PATH-wal" "$DB_PATH-shm"
    ok "Database wiped"
  fi
  ensure_db
  say "Running 2 fresh test cycles to populate history…"
  "$PYTHON_BIN" -m dashboard --db "$DB_PATH" run --trigger cli 2>&1 | tail -1
  "$PYTHON_BIN" -m dashboard --db "$DB_PATH" run --trigger manual 2>&1 | tail -1
  if [[ -f "$PROJECT_DIR/reports/evaluation_report.json" ]]; then
    "$PYTHON_BIN" -m dashboard --db "$DB_PATH" ingest-eval >/dev/null
    ok "Model evaluation ingested"
  fi
  ok "Demo data reset complete"
}

show_status() {
  heading "Demo status"
  local pids
  pids=$(server_pid_alive || true)
  if [[ -n "$pids" ]]; then
    ok "Server running on port $PORT (PID: $(echo $pids | tr '\n' ' '))"
  else
    warn "Server not running"
  fi
  if [[ -f "$DB_PATH" ]]; then
    local size
    size=$(du -h "$DB_PATH" | cut -f1)
    ok "Database: $DB_PATH ($size)"
    DB_PATH="$DB_PATH" "$PYTHON_BIN" - <<'PYEOF'
import os, sqlite3
c = sqlite3.connect(os.environ["DB_PATH"])
runs = c.execute(
    "SELECT COUNT(*), "
    "SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END), "
    "SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) "
    "FROM runs"
).fetchone()
evals = c.execute("SELECT COUNT(*) FROM model_evaluations").fetchone()[0]
print(f"  runs: {runs[0]} (passed: {runs[1] or 0}, failed: {runs[2] or 0})")
print(f"  model evaluations: {evals}")
PYEOF
  else
    warn "Database not initialised yet"
  fi
}

show_demo_cheatsheet() {
  cat <<EOF

${C_BOLD}${C_GREEN}════════════════════════════════════════════════════════════════════${C_RESET}
${C_BOLD}${C_GREEN}  🚀 DEMO IS READY${C_RESET}
${C_BOLD}${C_GREEN}════════════════════════════════════════════════════════════════════${C_RESET}

${C_BOLD}Open in your browser:${C_RESET}   ${C_CYAN}$URL/dashboard/${C_RESET}

${C_BOLD}Pages to walk through (in order):${C_RESET}

  1. ${C_CYAN}$URL/dashboard/${C_RESET}
     → Hero, KPIs, trend chart, "Run tests now" button

  2. ${C_CYAN}$URL/dashboard/runs${C_RESET}
     → Full append-only history of every test run

  3. ${C_CYAN}$URL/dashboard/runs/1${C_RESET}
     → One run in detail: failures, slowest tests, per-module coverage

  4. ${C_CYAN}$URL/dashboard/coverage${C_RESET}
     → Coverage sorted lowest first, with red/amber/green bars

  5. ${C_CYAN}$URL/dashboard/flaky${C_RESET}
     → Flaky-test scorer

  6. ${C_CYAN}$URL/dashboard/models${C_RESET}
     → RL vs predictive vs reactive comparison (cost savings, SLA)

  7. ${C_CYAN}$URL/dashboard/metrics${C_RESET}
     → Prometheus metrics for production monitoring

${C_BOLD}During the demo, in another terminal:${C_RESET}

  ${C_DIM}# Trigger a run via the API${C_RESET}
  curl -X POST $URL/dashboard/api/runs/trigger \\
    -H 'Content-Type: application/json' -d '{}'

  ${C_DIM}# Show Prometheus metrics${C_RESET}
  curl -s $URL/dashboard/metrics

  ${C_DIM}# Show extended health endpoint${C_RESET}
  curl -s $URL/health | python3 -m json.tool

${C_BOLD}Server controls:${C_RESET}

  ./demo.sh status         show what's running
  ./demo.sh logs           tail the server log
  ./demo.sh stop           stop the server cleanly
  ./demo.sh restart        stop + start
  ./demo.sh reset          wipe and reseed demo data

${C_BOLD}Numbers to memorize:${C_RESET}

  • ${C_BOLD}183${C_RESET} total tests, all passing in ~10 seconds
  • ${C_BOLD}38.75%${C_RESET} code coverage (with visible 0% gap on app/)
  • ${C_BOLD}66%${C_RESET} fewer scaling events than the HPA formula (simulated)
  • ${C_BOLD}2 vs 11${C_RESET} servers used (RL vs reactive)
  • ${C_BOLD}50,000${C_RESET} timesteps the RL agent was trained for

${C_DIM}For the full presentation script, see PRESENTATION.md.${C_DIM}
${C_DIM}For the live-demo walkthrough, see SETUP.md.${C_RESET}

EOF
}

# ----- Subcommand dispatcher ------------------------------------------------
cmd="${1:-start}"

case "$cmd" in
  start)
    check_prereqs
    ensure_db
    seed_demo_data
    start_server
    open_browser
    show_demo_cheatsheet
    ;;
  stop)
    stop_server
    ;;
  restart)
    stop_server
    check_prereqs
    ensure_db
    start_server
    open_browser
    show_demo_cheatsheet
    ;;
  reset)
    check_prereqs
    reset_db
    start_server
    open_browser
    show_demo_cheatsheet
    ;;
  status)
    show_status
    ;;
  logs)
    if [[ -f "$LOG_FILE" ]]; then
      tail -f "$LOG_FILE"
    else
      err "No log file at $LOG_FILE — has the server been started?"
      exit 1
    fi
    ;;
  open)
    open_browser
    ok "Opened $URL/dashboard/"
    ;;
  help|-h|--help)
    sed -n '2,15p' "$0" | sed 's/^# \?//'
    ;;
  *)
    err "Unknown command: $cmd"
    sed -n '2,15p' "$0" | sed 's/^# \?//'
    exit 1
    ;;
esac
