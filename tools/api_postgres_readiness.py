"""Bound the NAS API's cold-start wait without retrying any application work."""

import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from psycopg import Error, pq
from psycopg.conninfo import make_conninfo
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

WAIT_SECONDS = 180
POLL_SECONDS = 5
ping = pq.PGconn.ping


def probe(db_url: str) -> int:
    # Use the same libpq connection parameters (including TLS, host lists and
    # percent-decoded credentials) as the application, not a TCP port check.
    url = make_url(db_url)
    args, params = url.get_dialect()().create_connect_args(url)
    params.setdefault("connect_timeout", 3)
    conninfo = make_conninfo(*args, **params).encode()
    deadline = time.monotonic() + WAIT_SECONDS
    waiting = False
    while time.monotonic() < deadline:
        result = ping(conninfo)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if result == pq.Ping.OK:
            if waiting:
                print("[docker-entrypoint] PostgreSQL ready", flush=True)
            return 0
        if result not in (pq.Ping.NO_RESPONSE, pq.Ping.REJECT):
            return 2
        if not waiting:
            print("[docker-entrypoint] waiting for PostgreSQL", flush=True)
            waiting = True
        time.sleep(min(POLL_SECONDS, remaining))
    return 1


def wait_for_api_postgres(db_url: str | None) -> None:
    if not db_url or db_url.partition(":")[0] not in {
        "postgresql",
        "postgresql+psycopg",
        "postgresql+psycopg2",
    }:
        return

    # DNS resolution and multi-host libpq calls need not respect a single
    # connect_timeout. Bound the whole child, and never put its input in argv.
    def stop(signum, _frame):
        raise SystemExit(128 + signum)

    # PID 1 otherwise ignores the default SIGTERM during this new wait. Raising
    # here also asks subprocess.run to kill and reap its one owned child.
    own_sigterm = (
        threading.current_thread() is threading.main_thread()
        and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    )
    if own_sigterm:
        signal.signal(signal.SIGTERM, stop)
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve())],
            input=db_url.encode(),
            timeout=WAIT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("PostgreSQL readiness deadline exceeded") from None
    finally:
        if own_sigterm:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
    if result.returncode == 1:
        raise RuntimeError("PostgreSQL readiness deadline exceeded")
    if result.returncode != 0:
        raise RuntimeError(
            "PostgreSQL readiness check failed; check connection settings"
        )


if __name__ == "__main__":
    try:
        exit_code = probe(sys.stdin.buffer.read().decode())
    except (ArgumentError, Error, TypeError, ValueError, OverflowError):
        # A driver/URL error may contain the DSN. Emit only the classification.
        exit_code = 2
    sys.exit(exit_code)
