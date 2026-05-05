# Cloud Auto-Scaling Testing Dashboard — Setup & Demo Guide

A fully copy-pasteable walkthrough for a fresh machine, plus a stage-by-stage demo script for a live presentation.

---

## Table of Contents

- [Part A — One-time setup on a fresh machine](#part-a--one-time-setup-on-a-fresh-machine-5-minutes)
- [Part B — Live presentation script](#part-b--live-presentation-script)
- [Part C — Troubleshooting cheatsheet](#part-c--troubleshooting-cheatsheet)
- [Part D — Speaking notes](#part-d--speaking-notes-one-liners-to-memorize)

---

## Part A — One-time setup on a fresh machine (~5 minutes)

### A.0 — Prerequisites

You only need three things on the host:

| Tool | Version | Check command |
|---|---|---|
| Python | 3.12 | `python3 --version` |
| git | any | `git --version` |
| curl | any | `curl --version` |

If Python 3.12 isn't installed, grab it from [python.org/downloads](https://www.python.org/downloads/) (macOS) or `apt install python3.12 python3.12-venv` (Ubuntu).

### A.1 — Clone the repo

```bash
git clone <YOUR_REPO_URL> cloud_auto_scaling
cd cloud_auto_scaling
```

If you're on the original machine, just `cd` into the existing checkout.

### A.2 — Create the virtual environment

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

You should see `(.venv)` in your prompt.

### A.3 — Install dependencies (3 layers)

```bash
pip install -r requirements/requirements.txt
pip install -r requirements/requirements-autoscaler.txt
pip install -r requirements/requirements-dev.txt
```

What each layer is for:
- `requirements.txt` — Flask + boto3 + pandas (the running app)
- `requirements-autoscaler.txt` — torch, gymnasium, stable-baselines3, sklearn (the ML brain)
- `requirements-dev.txt` — pytest, pytest-json-report, pytest-cov, APScheduler (the dashboard)

Total install: ~700 MB, takes 2-3 minutes on a normal connection.

### A.4 — Initialize the dashboard database

```bash
python -m dashboard --db instance/dashboard.db init-db
```

Expected output: `Initialised dashboard database at instance/dashboard.db`

### A.5 — Verify everything works (sanity test)

```bash
python -m pytest -q
```

Expected: `178 passed in ~5s`. If you see this, **the project is ready to demo**.

---

## Part B — Live presentation script

The whole demo runs in **~7 minutes** with 7 scenes. Have **two terminals** open side-by-side, plus a browser. Markings: **say** vs **do**.

### Setup before walking on stage (30 seconds)

```bash
# Terminal 1 — keep this one for the running server
cd cloud_auto_scaling && source .venv/bin/activate

# Terminal 2 — keep this one for live commands
cd cloud_auto_scaling && source .venv/bin/activate
```

Open these browser tabs in order:

1. http://127.0.0.1:5000/dashboard/
2. http://127.0.0.1:5000/dashboard/runs
3. http://127.0.0.1:5000/dashboard/coverage
4. http://127.0.0.1:5000/dashboard/flaky
5. http://127.0.0.1:5000/dashboard/models
6. http://127.0.0.1:5000/dashboard/metrics

---

### Scene 1 — "What problem are we solving?" (45 seconds, no commands)

> "This is a cloud auto-scaling system written in Python — about 90 modules including reinforcement learning policies, anomaly detection, and a Kubernetes controller. The hard question for any project this size is: **'Are we actually getting better, or are we shipping regressions?'** So I built an automated testing dashboard that runs the entire test suite, tracks pass/fail history, measures code coverage, scores flaky tests, and ingests ML model evaluations — all behind a single web UI."

---

### Scene 2 — Run the test suite from the command line (60 seconds)

**In Terminal 2:**

```bash
python -m dashboard --db instance/dashboard.db run --trigger cli
```

> *(while it runs, ~10 seconds)* "What you're seeing is the dashboard launching pytest in a subprocess, capturing structured JSON output, parsing both the test results and the coverage report, then writing them into SQLite atomically — a single transaction so we never have half-written runs. Note: it's running in an isolated process, so the dashboard process can never be corrupted by the tests it runs."

Expected output:
```
Run #X  status=passed  total=178 passed=178 failed=0 skipped=0 errors=0  coverage=37.02%
Duration: 7.85s
```

> "178 tests, 100% pass rate, 37% coverage, finished in under 8 seconds. Now let's see this in the UI."

---

### Scene 3 — Boot the web dashboard (30 seconds)

**In Terminal 1:**

```bash
DASHBOARD_DB_PATH=instance/dashboard.db DASHBOARD_QUEUE_AUTOSTART=true APP_ENV=development \
  python -m flask --app wsgi:app run --port 5000
```

Wait until you see `Running on http://127.0.0.1:5000`. **Open the browser to `http://127.0.0.1:5000/dashboard/`**.

---

### Scene 4 — Tour the UI (3 minutes — this is the centrepiece)

#### Tab 1: Overview — `http://127.0.0.1:5000/dashboard/`

**Point at the screen:**

> "This is the overview. The hero shows the most recent run — 'All systems green', 178 of 178 tests passing, 37% coverage. The four KPI cards on the left show pass rate, failures, coverage, and duration. The chart below it is **historical** — every run we've ever recorded, with pass rate as the green area and coverage as the dashed amber line. So if coverage starts dropping, you see it instantly."

> "And the orange button on the right — 'Run tests now' — actually triggers a full pytest invocation through the queue. Watch."

**Click "Run tests now".**

> "The button just disabled itself, the dot is pulsing. The status text now says 'Running (manual)'. Underneath, we're actually running the entire 178-test suite again. The page polls the API every 4 seconds, and when the run finishes, the page reloads automatically and you'll see the new run at the top of the table."

Wait ~10 seconds for the run to complete and the page to refresh.

> "Done. New row in the recent runs table. New point on the chart."

#### Tab 2: Runs list — click "Runs" in the nav

> "This is the full append-only history — every run, with its trigger source: `cli` for command-line, `manual` for that button I just clicked, `scheduled` for cron, `ci` for GitHub Actions. Each row links to a detail view."

**Click on the most recent run.**

#### Tab 3: Run detail

> "This is what one run looks like in detail. KPI strip at the top with all the counts, then if there were failures we'd see them with stack traces — none here. Below that, the **slowest tests** — useful for finding tests that are silently getting slower over time. And at the bottom, **per-module coverage** with proportional bars. You can see right now, the `app/` directory" — *scroll down* — "is at 0% — that's a real gap in our test suite, and the dashboard is doing exactly what it's supposed to do: tell us the truth, even when it's uncomfortable."

#### Tab 4: Coverage — click "Coverage" in the nav

> "Same data, but sorted lowest first, with three colour bands: red below 50%, amber below 80%, green above. So you can see at a glance where to focus."

#### Tab 5: Flaky tests — click "Flaky tests"

> "This is the flaky-test scorer. The score is the number of pass/fail flips divided by run count. A test that always passes scores zero. A test that flips on every run scores one. Right now everything is zero because we haven't had any failures, but if we ever do, the worst offenders show up at the top automatically."

#### Tab 6: Model — click "Model"

> "Now the auto-scaling-specific tab. The system supports three scaling strategies: **reactive** (raw threshold-based scaling), **predictive** (LSTM-based forecasting), and an **RL agent** trained with PPO. We need to know if the RL agent is actually beating the baselines."

> "Up top: cost savings vs reactive — **+82.2%**. SLA violations: 1. Model fingerprint — that's a SHA-256 of the policy artifacts, so every evaluation is tagged with the exact model version it ran against."

> "The table below it puts all three head-to-head: avg replicas, avg latency, max latency, scaling events, SLA violations, and total cost. The RL row is highlighted in amber. You can see the RL agent uses 2 replicas where reactive uses 11 — that's where the cost savings come from. But it has 1 SLA violation — that's the real tradeoff this dashboard surfaces."

---

### Scene 5 — The DevOps surface (90 seconds)

#### CI ingest endpoint

**In Terminal 2:**

> "This dashboard isn't just a UI — it's a service. CI can POST results in. Let me prove it."

```bash
curl -s -X POST http://127.0.0.1:5000/dashboard/api/runs \
  -H 'Content-Type: application/json' \
  -d '{
    "trigger": "ci",
    "git_sha": "demo-commit-abc",
    "started_at": "2026-05-05T18:00:00Z",
    "finished_at": "2026-05-05T18:00:30Z",
    "pytest_exit_code": 0,
    "pytest_report": {
      "duration": 30.0,
      "summary": {"total": 5, "passed": 5, "failed": 0, "skipped": 0, "error": 0},
      "tests": [
        {"nodeid": "ci/test_a.py::a", "outcome": "passed", "call": {"duration": 0.1}},
        {"nodeid": "ci/test_a.py::b", "outcome": "passed", "call": {"duration": 0.2}},
        {"nodeid": "ci/test_a.py::c", "outcome": "passed", "call": {"duration": 0.3}},
        {"nodeid": "ci/test_a.py::d", "outcome": "passed", "call": {"duration": 0.4}},
        {"nodeid": "ci/test_a.py::e", "outcome": "passed", "call": {"duration": 0.5}}
      ]
    }
  }'
```

Expected: `{"run_id": X, "status": "passed"}`

> "That's a synthetic CI payload. In production, this exact endpoint is called by GitHub Actions on every push. The workflow is at `.github/workflows/test-dashboard.yml`. It runs pytest, uploads the JSON artifacts, and POSTs them here with a bearer token."

#### Prometheus metrics

```bash
curl -s http://127.0.0.1:5000/dashboard/metrics
```

> "This is a Prometheus exposition. Eight metrics — last run age, pass rate, coverage, status, duration, total runs, queue in-flight, and queue backlog. Drops straight into the existing Grafana stack the autoscaler already uses. So you can alert when coverage drops below 80%, or when the dashboard hasn't run a test in 24 hours."

**Show specific lines:**

```bash
curl -s http://127.0.0.1:5000/dashboard/metrics | grep -E "^dashboard_(last_run|runs_total|queue)"
```

#### Extended health check

```bash
curl -s http://127.0.0.1:5000/health | python3 -m json.tool
```

> "And the existing `/health` endpoint is now augmented — it returns a `dashboard` block with the last run age and queue state. So Kubernetes liveness probes can detect dashboard staleness without any new moving parts."

---

### Scene 6 — The RL evaluation pipeline (45 seconds)

**In Terminal 2:**

```bash
python -m dashboard --db instance/dashboard.db ingest-eval
```

> "This pulls the latest model evaluation from disk — it reads `reports/evaluation_report.json` produced by the autoscaler's evaluation runner, computes a SHA-256 fingerprint of the policy artifacts, and inserts it into the dashboard's history."

Expected output:
```
Ingested evaluation #X from /path/to/reports/evaluation_report.json
```

```bash
python -m dashboard --db instance/dashboard.db list-evals
```

> "Now I can see every evaluation we've ever run, indexed by model fingerprint. So if I retrain the RL agent and the cost savings drop from 82% to 60%, I know exactly which model version regressed."

---

### Scene 7 — Closing (30 seconds, no commands)

> "To recap: 178 tests run end-to-end through a UI, with full coverage tracking, flaky-test detection, ML model performance monitoring, scheduled runs, CI ingest, Prometheus metrics — all behind a single Flask blueprint, persisted in SQLite, with zero new infrastructure. The whole dashboard is 25 Python files, 52 of its own tests, and it ships in the same Docker image as the existing app."

> "Questions?"

---

## Part C — Troubleshooting cheatsheet

### "Address already in use" on port 5000

```bash
lsof -ti:5000 | xargs kill
```

### Module import errors when running `python -m dashboard`

You forgot to activate the venv. Run `source .venv/bin/activate` first.

### `pytest` not found

```bash
pip install -r requirements/requirements-dev.txt
```

### The "Run now" button asks for a username/password

Auth is on. For the demo, **don't set** `DASHBOARD_AUTH_USER`/`DASHBOARD_AUTH_PASSWORD_HASH` — the dev-mode default is permissive.

### The Models page is empty

Run `python -m dashboard --db instance/dashboard.db ingest-eval` first.

### A run got stuck "in flight"

Restart Flask. The queue lives in-process and resets cleanly.

### Reset the dashboard to a clean slate

```bash
rm -rf instance/
python -m dashboard --db instance/dashboard.db init-db
python -m dashboard --db instance/dashboard.db run
python -m dashboard --db instance/dashboard.db ingest-eval
```

That gives you a single clean run + one model evaluation, ready to demo.

---

## Part D — Speaking notes (one-liners to memorize)

| When showing | Say |
|---|---|
| The trend chart | "Pass rate in green, coverage in amber. If either drops, we see it." |
| The Run-now button | "It launches pytest in a subprocess. Single-flight queue, no overlap." |
| Per-module coverage | "Truth in advertising — `app/` is 0%, that's a real gap." |
| The flaky page | "Score = transitions ÷ run count. Zero is stable, one is broken." |
| The Models page | "RL beats reactive on cost by 82%, but trades 1 SLA violation for it." |
| The metrics endpoint | "Prometheus format. Plugs into the existing Grafana stack." |
| The CI POST | "GitHub Actions runs pytest, then POSTs the JSON here. Same code path as the scheduler." |

---

## Reference — Dashboard environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DASHBOARD_ENABLED` | `true` | Mount the `/dashboard/*` blueprint |
| `DASHBOARD_DB_PATH` | `instance/dashboard.db` | SQLite file location |
| `DASHBOARD_QUEUE_AUTOSTART` | `true` | Spin up the run worker on app boot |
| `DASHBOARD_RUN_TIMEOUT_SECONDS` | `1800` | Wall-clock cap per pytest invocation |
| `DASHBOARD_SCHEDULER_ENABLED` | `false` | Enable APScheduler cron triggers |
| `DASHBOARD_SCHEDULE_CRON` | `0 */6 * * *` | Cron expression (every 6h default) |
| `DASHBOARD_AUTH_USER` | `""` | HTTP Basic username for write endpoints |
| `DASHBOARD_AUTH_PASSWORD_HASH` | `""` | Werkzeug-style password hash |
| `DASHBOARD_INGEST_TOKEN` | `""` | Bearer token for `POST /api/runs` |

In **production** (`APP_ENV=production`), unset auth variables cause write endpoints to return `503` instead of falling open — fail-closed by design.

## Reference — Dashboard endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/dashboard/` | Overview KPIs + trend chart |
| GET | `/dashboard/runs` | Append-only run history |
| GET | `/dashboard/runs/<id>` | One run in detail (failures, slowest, coverage) |
| GET | `/dashboard/coverage` | Per-module coverage of the latest run |
| GET | `/dashboard/flaky` | Flaky-test leaderboard |
| GET | `/dashboard/models` | RL vs predictive vs reactive comparison |
| GET | `/dashboard/metrics` | Prometheus exposition |
| GET | `/dashboard/api/runs` | JSON run history |
| GET | `/dashboard/api/runs/<id>` | JSON run detail |
| GET | `/dashboard/api/coverage` | JSON latest coverage |
| GET | `/dashboard/api/flaky` | JSON flaky leaderboard |
| GET | `/dashboard/api/health` | Queue + last-run status |
| GET | `/dashboard/api/models/evaluations` | JSON evaluation history |
| POST | `/dashboard/runs/trigger` | HTML form: queue a run (auth) |
| POST | `/dashboard/api/runs/trigger` | JSON: queue a run (auth) |
| POST | `/dashboard/api/runs` | CI ingest endpoint (token) |
| POST | `/dashboard/api/models/ingest` | Pull `reports/evaluation_report.json` (auth) |

## Reference — CLI commands

```bash
python -m dashboard --db instance/dashboard.db init-db          # create the SQLite db
python -m dashboard --db instance/dashboard.db run              # run pytest + ingest
python -m dashboard --db instance/dashboard.db show-latest      # one-line summary
python -m dashboard --db instance/dashboard.db list-runs        # paginated history
python -m dashboard --db instance/dashboard.db show-run <id>    # full detail
python -m dashboard --db instance/dashboard.db ingest-eval      # import RL evaluation
python -m dashboard --db instance/dashboard.db list-evals       # evaluation history
```

Good luck with the demo.
