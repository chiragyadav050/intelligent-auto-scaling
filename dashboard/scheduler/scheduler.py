"""APScheduler bootstrap with file-lock leader election.

If multiple gunicorn workers each tried to start the scheduler, every cron
trigger would fire N times. ``start_if_leader`` opens an advisory file lock
(``fcntl.flock`` LOCK_EX | LOCK_NB) — only the worker that wins the race
returns a live scheduler; the rest get ``None`` and stay quiet.

The lock file lives next to the SQLite db so it inherits the dashboard's
PVC on k8s.
"""

from __future__ import annotations

import atexit
import fcntl
import logging
import os
import signal
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from dashboard.runner.queue import RunQueue, TriggerRequest

logger = logging.getLogger(__name__)


class SchedulerLeader:
    """Hold an exclusive file lock for the lifetime of this process."""

    def __init__(self, lock_path: Path) -> None:
        self._lock_path = lock_path
        self._fd: Optional[int] = None

    def acquire(self) -> bool:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self._lock_path), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            os.close(fd)
            return False
        os.write(fd, f"pid={os.getpid()}\n".encode("utf-8"))
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


_scheduler: Optional[BackgroundScheduler] = None
_leader: Optional[SchedulerLeader] = None


def start_if_leader(
    *,
    queue: RunQueue,
    repo_root: Path,
    db_path: Path,
    cron_expression: str,
    timeout_seconds: int,
    lock_path: Optional[Path] = None,
) -> Optional[BackgroundScheduler]:
    """Start the scheduler if (and only if) we win the leader lock.

    Returns the running scheduler, or ``None`` if another process holds
    the lock.
    """
    global _scheduler, _leader

    if _scheduler is not None:
        return _scheduler

    lock_path = lock_path or (db_path.parent / ".scheduler.lock")
    leader = SchedulerLeader(lock_path)
    if not leader.acquire():
        logger.info("Another process holds %s — scheduler disabled here", lock_path)
        return None

    try:
        trigger = CronTrigger.from_crontab(cron_expression)
    except ValueError as exc:
        leader.release()
        logger.error("Invalid DASHBOARD_SCHEDULE_CRON %r: %s", cron_expression, exc)
        return None

    scheduler = BackgroundScheduler(timezone="UTC")

    def _job() -> None:
        ok = queue.enqueue(
            TriggerRequest(
                trigger="scheduled",
                repo_root=repo_root,
                db_path=db_path,
                timeout_seconds=timeout_seconds,
            )
        )
        if not ok:
            logger.warning(
                "Scheduled run skipped — worker is still busy with the previous run"
            )

    scheduler.add_job(
        _job, trigger=trigger, id="dashboard.scheduled-run", replace_existing=True
    )
    scheduler.start()
    logger.info("Scheduler started (cron=%r, lock=%s)", cron_expression, lock_path)

    _scheduler = scheduler
    _leader = leader
    atexit.register(stop_scheduler)
    # Best-effort handler so SIGTERM in containers releases the lock.
    try:
        signal.signal(signal.SIGTERM, lambda *_: stop_scheduler())
    except (ValueError, OSError):
        pass

    return scheduler


def stop_scheduler() -> None:
    global _scheduler, _leader
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
        except Exception:
            logger.exception("Error shutting down scheduler")
        _scheduler = None
    if _leader is not None:
        _leader.release()
        _leader = None
