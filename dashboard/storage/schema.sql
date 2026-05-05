-- Testing dashboard schema. Append-only history tables; flaky_index is a
-- materialised view recomputed on each ingest.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT    NOT NULL,
    finished_at     TEXT,
    trigger         TEXT    NOT NULL CHECK (trigger IN ('manual', 'scheduled', 'ci', 'cli')),
    git_sha         TEXT,
    status          TEXT    NOT NULL CHECK (status IN ('running', 'passed', 'failed', 'errored', 'timeout')),
    duration_ms     INTEGER NOT NULL DEFAULT 0,
    total           INTEGER NOT NULL DEFAULT 0,
    passed          INTEGER NOT NULL DEFAULT 0,
    failed          INTEGER NOT NULL DEFAULT 0,
    skipped         INTEGER NOT NULL DEFAULT 0,
    errors          INTEGER NOT NULL DEFAULT 0,
    coverage_pct    REAL,
    pytest_exit_code INTEGER,
    notes           TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_started_at ON runs(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status     ON runs(status);

CREATE TABLE IF NOT EXISTS test_results (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    nodeid       TEXT    NOT NULL,
    module       TEXT    NOT NULL,
    file         TEXT    NOT NULL,
    classname    TEXT,
    name         TEXT    NOT NULL,
    outcome      TEXT    NOT NULL CHECK (outcome IN ('passed', 'failed', 'skipped', 'error', 'xfailed', 'xpassed')),
    duration_ms  INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    error_trace   TEXT
);

CREATE INDEX IF NOT EXISTS idx_test_results_run     ON test_results(run_id);
CREATE INDEX IF NOT EXISTS idx_test_results_nodeid  ON test_results(nodeid);
CREATE INDEX IF NOT EXISTS idx_test_results_outcome ON test_results(outcome);

CREATE TABLE IF NOT EXISTS coverage_modules (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    module_path  TEXT    NOT NULL,
    statements   INTEGER NOT NULL DEFAULT 0,
    missed       INTEGER NOT NULL DEFAULT 0,
    branches     INTEGER NOT NULL DEFAULT 0,
    partial      INTEGER NOT NULL DEFAULT 0,
    percent      REAL    NOT NULL DEFAULT 0.0
);

CREATE INDEX IF NOT EXISTS idx_coverage_run    ON coverage_modules(run_id);
CREATE INDEX IF NOT EXISTS idx_coverage_module ON coverage_modules(module_path);

CREATE TABLE IF NOT EXISTS flaky_index (
    nodeid           TEXT PRIMARY KEY,
    last_seen_run_id INTEGER REFERENCES runs(id) ON DELETE SET NULL,
    fail_count       INTEGER NOT NULL DEFAULT 0,
    run_count        INTEGER NOT NULL DEFAULT 0,
    transitions      INTEGER NOT NULL DEFAULT 0,
    flake_score      REAL    NOT NULL DEFAULT 0.0,
    updated_at       TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_flaky_score ON flaky_index(flake_score DESC);

CREATE TABLE IF NOT EXISTS model_evaluations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at  TEXT    NOT NULL,
    model_sha    TEXT,
    pattern      TEXT,
    duration_steps INTEGER,
    cost_savings_pct REAL,
    sla_violations INTEGER,
    avg_latency  REAL,
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_model_evals_recorded ON model_evaluations(recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_model_evals_sha      ON model_evaluations(model_sha);
