"""Fail-closed authentication demand from the inspected worker controller lease."""

import logging
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from threading import Lock
from time import monotonic

from .collection_engine_restart import runtime_root

_logger = logging.getLogger(__name__)
_last_warning: dict[str, float] = {}
_warning_lock = Lock()


def _unavailable(reason: str) -> bool:
    # Shared by status reads and recovery checks. Only fixed categories enter the log.
    with _warning_lock:
        current = monotonic()
        if reason in _last_warning and current - _last_warning[reason] < 60:
            return False
        _last_warning[reason] = current
    _logger.warning("collection_worker_lease_unavailable reason=%s", reason)
    return False


def collection_workers_available(*, root=None, now=None):
    """The controller renews this lease only after inspecting running workers.

    A solver heartbeat or configured worker count is not collection evidence.
    Read only: an absent control database must not be created by the auth API.
    """
    path = (
        (runtime_root() if root is None else Path(root))
        / "control"
        / "pc2-engine-restart.sqlite3"
    )
    try:
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        ) as db:
            row = db.execute("SELECT heartbeat FROM controller WHERE id=1").fetchone()
        if not row:
            return _unavailable("missing")
        seen = float(row[0])
        # A heartbeat can be committed between opening the DB and reading its WAL
        # snapshot. Compare with the time of observation, not the start of I/O.
        current = time.time() if now is None else float(now)
    except (OSError, sqlite3.Error):
        return _unavailable("read_error")
    except (TypeError, ValueError, OverflowError):
        return _unavailable("invalid")
    if not math.isfinite(current) or not math.isfinite(seen):
        return _unavailable("invalid")
    if seen > current:
        return _unavailable("future")
    if current - seen > 30:
        return _unavailable("expired")
    return True
