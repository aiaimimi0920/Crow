"""One explicitly enabled host controller for settings and engine restarts."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from .collection_control_lock import OperationLockBusy, operation_lock
from .controller_receipts import deliver_receipt
from .pc2_collection_progress_watchdog import CollectionProgressWatchdog
from .pc2_collection_watchdog import CollectionWatchdog
from .pc2_engine_controller import (
    ControllerError,
    EngineController,
    MailboxClient,
    run_docker,
    validate_command,
)
from .pc2_settings_controller import SettingsClient, SettingsController
from .pc2_settings_runtime import SettingsRuntime, write_private
from .pc2_settings_runtime import run as run_stdout
from .pc2_worker_watchdog import WorkerWatchdog


class StepDockerCache:
    """Deduplicate bulk Compose inventory reads within one controller step."""

    def __init__(self, *, process_runner=run_docker, text_runner=run_stdout):
        self._process_runner = process_runner
        self._text_runner = text_runner
        self._cache: dict[tuple[str, ...], str] = {}

    def clear(self) -> None:
        self._cache.clear()

    @staticmethod
    def _bulk_read_key(arguments: list[str]) -> tuple[str, ...] | None:
        key = tuple(arguments)
        if key[:2] == ("ps", "-aq"):
            return key
        if key[:1] == ("inspect",) and len(key) > 2:
            return key
        return None

    @staticmethod
    def _is_read_only(arguments: list[str]) -> bool:
        if not arguments:
            return True
        if arguments[0] in {"ps", "inspect", "exec"}:
            return True
        return arguments[0] == "compose" and "config" in arguments

    def run_text(self, arguments: list[str], timeout: int = 60) -> str:
        cache_key = self._bulk_read_key(arguments)
        if cache_key is not None and cache_key in self._cache:
            return self._cache[cache_key]
        if not self._is_read_only(arguments):
            self._cache.clear()
        output = self._text_runner(arguments, timeout=timeout)
        if cache_key is not None:
            self._cache[cache_key] = output
        return output

    def run_process(
        self, arguments: list[str], *, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        cache_key = self._bulk_read_key(arguments)
        if cache_key is not None and cache_key in self._cache:
            return subprocess.CompletedProcess(
                ["docker", *arguments], 0, stdout=self._cache[cache_key], stderr=""
            )
        if not self._is_read_only(arguments):
            self._cache.clear()
        completed = self._process_runner(arguments, timeout=timeout)
        if cache_key is not None:
            self._cache[cache_key] = completed.stdout
        return completed


def unavailable_event(error):
    """Expose actionable categories, never exception text containing credentials."""
    reason = "runtime_unavailable"
    if isinstance(error, ValueError) and str(error) == (
        "Live settings drift from provisioned Compose; refusing to overwrite"
    ):
        reason = "settings_drift"
    elif isinstance(error, subprocess.TimeoutExpired):
        reason = "command_timeout"
    elif isinstance(error, OSError):
        reason = "transport_or_filesystem_unavailable"
    return json.dumps(
        {
            "event": "collection_controller_unavailable",
            "reason": reason,
            "error_type": type(error).__name__,
            "operation_replayed": False,
        }
    )


class OperationLockLog:
    """Summarize missed polls without treating a lock acquisition as business success."""

    def __init__(self):
        self.skipped = 0
        self.started = self.last_report = 0.0

    def busy(self):
        now = time.monotonic()
        self.skipped += 1
        if self.skipped == 1:
            self.started = now
        elif now - self.last_report < 60:
            return
        self.last_report = now
        self._report("collection_controller_lock_busy", now)

    def acquired(self):
        if self.skipped:
            self._report("collection_controller_lock_acquired", time.monotonic())
            self.skipped = 0

    def _report(self, event, now):
        print(
            json.dumps(
                {
                    "event": event,
                    "skipped_polls": self.skipped,
                    "wait_seconds": int(now - self.started),
                    "operation_replayed": False,
                }
            ),
            flush=True,
        )


class RestartController:
    def __init__(self, client, engine, root):
        self.client, self.engine, self.root = client, engine, Path(root)
        self.journal = self.root / "restart-receipt.json"

    def persist(self, receipt):
        staged = self.root / "restart-receipt.new"
        if staged.exists():
            staged.unlink()
        write_private(staged, receipt)
        os.replace(staged, self.journal)

    def step(self):
        if self.journal.exists():
            deliver_receipt(self.client, self.journal)
            return
        self.engine.inspect()
        command = self.client.post("poll", {}).get("command")
        if command:
            command = validate_command(command)
            receipt = {
                "request_id": command["request_id"],
                "claim": command["claim"],
                "result": "controller_interrupted",
            }
            self.persist(receipt)
            receipt["result"] = self.engine.restart()
            self.persist(receipt)


def step(
    root,
    settings,
    restart,
    watchdog=None,
    progress_watchdog=None,
    worker_watchdog=None,
    *,
    lock_log=None,
):
    with operation_lock(root):
        if lock_log is not None:
            lock_log.acquired()
        if (root / "release-operation.json").exists():
            raise ControllerError("Release result needs reconciliation")
        if (
            worker_watchdog is not None
            and not settings.journal.exists()
            and not restart.journal.exists()
            and worker_watchdog.step()
            in {"restart_requested", "reconciliation_required"}
        ):
            return
        if (
            watchdog is not None
            and not settings.journal.exists()
            and not restart.journal.exists()
            and watchdog.step() == "restart_requested"
        ):
            return
        if (
            progress_watchdog is not None
            and not settings.journal.exists()
            and not restart.journal.exists()
            and progress_watchdog.step() == "restart_requested"
        ):
            return
        # Deliver an earlier restart result before polling for new settings mutations.
        if restart.journal.exists():
            restart.step()
            return
        # An uncertain settings operation must not be followed by a restart.
        settings.step()
        if settings.journal.exists():
            return
        restart.step()


def run_loop(
    root, docker_cache, settings, restart, watchdog, progress_watchdog, worker_watchdog
):
    lock_log = OperationLockLog()
    with operation_lock(root, name="controller.lock"):
        while True:
            docker_cache.clear()
            try:
                step(
                    root,
                    settings,
                    restart,
                    watchdog,
                    progress_watchdog,
                    worker_watchdog,
                    lock_log=lock_log,
                )
            except OperationLockBusy:
                lock_log.busy()
            except (
                OSError,
                ValueError,
                RuntimeError,
                subprocess.SubprocessError,
                ControllerError,
            ) as error:
                print(unavailable_event(error), flush=True)
            time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", required=True)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--ca-file", required=True, type=Path)
    parser.add_argument("--runtime-root", required=True, type=Path)
    parser.add_argument("--compose-file", required=True, type=Path)
    parser.add_argument("--env-file", action="append", type=Path, default=[])
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if not args.run or os.name != "posix":
        parser.error("--run on the PC2 Linux host is required")
    compose = []
    for path in args.env_file:
        compose.extend(["--env-file", str(path.resolve(strict=True))])
    compose.extend(["-f", str(args.compose_file.resolve(strict=True))])
    docker_cache = StepDockerCache()
    runtime = SettingsRuntime(
        args.runtime_root.resolve(), compose, runner=docker_cache.run_text
    )
    settings = SettingsController(
        SettingsClient(args.api_base, args.token_file, ca_file=args.ca_file), runtime
    )
    restart = RestartController(
        MailboxClient(args.api_base, args.token_file, ca_file=args.ca_file),
        EngineController(run=docker_cache.run_process),
        runtime.root,
    )
    watchdog = CollectionWatchdog(runtime.root, runner=docker_cache.run_text)
    progress_watchdog = CollectionProgressWatchdog(
        runtime.root, runner=docker_cache.run_text
    )
    worker_watchdog = WorkerWatchdog(runtime.root, runner=docker_cache.run_text)
    run_loop(
        runtime.root,
        docker_cache,
        settings,
        restart,
        watchdog,
        progress_watchdog,
        worker_watchdog,
    )


if __name__ == "__main__":
    main()
