"""In-process run queue.

Single background thread consumes one job at a time. New triggers are
rejected (``enqueue`` returns ``False``) while a run is in flight, so the
SQLite db never sees overlapping writers and the host can't be DoS'd by a
runaway "Run now" button.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from dashboard.ingest.parser import build_payload
from dashboard.runner.pytest_runner import (
    PytestRunner,
    RunOptions,
    default_pytest_args,
)
from dashboard.storage.repository import RunRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TriggerRequest:
    trigger: str  # 'manual' | 'scheduled' | 'ci' | 'cli'
    repo_root: Path
    db_path: Path
    timeout_seconds: int = 1800
    include_slow: bool = False
    include_aws: bool = False


@dataclass
class QueueState:
    """Snapshot of the worker loop, returned by ``RunQueue.state()``."""

    in_flight: bool = False
    in_flight_trigger: Optional[str] = None
    started_at: Optional[datetime] = None
    last_finished_at: Optional[datetime] = None
    last_run_id: Optional[int] = None
    last_status: Optional[str] = None
    backlog: int = 0


class RunQueue:
    """Single-consumer queue with depth=1 + lifecycle hooks."""

    def __init__(self, *, max_depth: int = 1) -> None:
        self._max_depth = max_depth
        self._q: "queue.Queue[TriggerRequest]" = queue.Queue(maxsize=max_depth)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._state = QueueState()

    # ----- lifecycle ---------------------------------------------------- #

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name="dashboard-run-worker", daemon=True
        )
        self._thread.start()
        logger.info("Dashboard run queue started")

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        # Drop a sentinel so the worker's blocking get() returns.
        try:
            self._q.put_nowait(None)  # type: ignore[arg-type]
        except queue.Full:
            pass
        if self._thread:
            self._thread.join(timeout)
        self._thread = None
        logger.info("Dashboard run queue stopped")

    # ----- public API --------------------------------------------------- #

    def enqueue(self, request: TriggerRequest) -> bool:
        try:
            self._q.put_nowait(request)
        except queue.Full:
            return False
        with self._lock:
            self._state.backlog = self._q.qsize()
        return True

    def state(self) -> QueueState:
        with self._lock:
            self._state.backlog = self._q.qsize()
            return QueueState(**self._state.__dict__)

    # ----- worker loop -------------------------------------------------- #

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                req = self._q.get(timeout=1.0)
            except queue.Empty:
                continue
            if req is None:
                break
            try:
                self._execute(req)
            except Exception:
                logger.exception("Run worker hit an unhandled exception")
            finally:
                self._q.task_done()
                with self._lock:
                    self._state.in_flight = False
                    self._state.in_flight_trigger = None
                    self._state.started_at = None

    def _execute(self, req: TriggerRequest) -> None:
        with self._lock:
            self._state.in_flight = True
            self._state.in_flight_trigger = req.trigger
            self._state.started_at = datetime.now(timezone.utc)

        pytest_args = default_pytest_args(
            include_slow=req.include_slow,
            include_aws=req.include_aws,
        )
        options = RunOptions(
            repo_root=req.repo_root,
            timeout_seconds=req.timeout_seconds,
            pytest_args=pytest_args,
            enable_coverage=True,
        )
        runner = PytestRunner(options)
        artifacts = runner.run()

        payload = build_payload(
            started_at=artifacts.started_at,
            finished_at=artifacts.finished_at,
            trigger=req.trigger,
            pytest_report=artifacts.pytest_report,
            coverage_report=artifacts.coverage_report,
            pytest_exit_code=(
                -1 if artifacts.timed_out else artifacts.exit_code
            ),
            git_sha=artifacts.git_sha,
            notes="timeout" if artifacts.timed_out else None,
        )

        repo = RunRepository.from_path(req.db_path)
        try:
            run_id = repo.insert_run(payload)
        finally:
            repo.close()

        with self._lock:
            self._state.last_finished_at = datetime.now(timezone.utc)
            self._state.last_run_id = run_id
            self._state.last_status = payload.summary.status

        logger.info(
            "Run worker completed",
            extra={
                "run_id": run_id,
                "status": payload.summary.status,
                "trigger": req.trigger,
            },
        )


# Module-level singleton so Flask, the scheduler, and the CLI all share
# one worker per process.
_singleton_lock = threading.Lock()
_singleton: Optional[RunQueue] = None


def get_queue() -> RunQueue:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = RunQueue()
        return _singleton


def reset_queue_for_tests() -> None:
    """Drop the singleton — used by tests that need an isolated worker."""
    global _singleton
    with _singleton_lock:
        if _singleton is not None:
            _singleton.stop(timeout=2.0)
        _singleton = None
