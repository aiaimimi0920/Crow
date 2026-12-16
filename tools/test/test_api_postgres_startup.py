import json
import signal
import subprocess

import pytest
from psycopg import pq
from psycopg.conninfo import conninfo_to_dict

from tools import docker_entrypoint, run_isolated_collection_api

DB_URL = "postgresql+psycopg://u:private%2Fvalue@postgres:5432/db?sslmode=require"


@pytest.mark.parametrize("prefix", ["CROW", "FAPAI"])
def test_api_config_keeps_db_out_of_argv_log_and_print_config(
    monkeypatch, capsys, prefix
):
    for key in ("RUN_MODE", "DB_URL"):
        for alias in ("CROW_", "FAPAI_"):
            monkeypatch.delenv(alias + key, raising=False)
    monkeypatch.setenv(prefix + "_RUN_MODE", "api")
    monkeypatch.setenv(prefix + "_DB_URL", DB_URL)
    commands = []
    monkeypatch.setattr(docker_entrypoint, "run_startup_checks", lambda env: None)
    monkeypatch.setattr(
        docker_entrypoint.os, "execvp", lambda _, args: commands.append(args)
    )
    docker_entrypoint.main()
    (command,) = commands
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err + " ".join(command)
    configs = []
    monkeypatch.setattr(
        run_isolated_collection_api, "run_server", lambda cfg: configs.append(cfg)
    )
    run_isolated_collection_api.main(command[2:])
    assert configs[0]["db_url"] == DB_URL
    for args in (command[2:], ["--db-url", DB_URL]):
        assert run_isolated_collection_api.main([*args, "--print-config"]) == 0
        printable = capsys.readouterr().out
        assert json.loads(printable)["db_url"] == "[REDACTED]"
        assert "private" not in printable and "sslmode" not in printable


def test_missing_or_conflicting_inherited_db_fails_closed(monkeypatch, capsys):
    monkeypatch.delenv("CROW_DB_URL", raising=False)
    monkeypatch.delenv("FAPAI_DB_URL", raising=False)
    with pytest.raises(SystemExit) as exc:
        run_isolated_collection_api.main(["--db-from-env", "--print-config"])
    assert exc.value.code == 2
    monkeypatch.setenv("CROW_DB_URL", DB_URL)
    monkeypatch.setenv("FAPAI_DB_URL", "another-private-value")
    from src.project_environment import EnvironmentAliasConflict

    with pytest.raises(EnvironmentAliasConflict) as exc:
        run_isolated_collection_api.main(["--db-from-env", "--print-config"])
    assert "private" not in str(exc.value) + capsys.readouterr().err


def test_driver_startup_error_does_not_log_connection_details(monkeypatch, capsys):
    from sqlalchemy.exc import ArgumentError

    def fail(_):
        raise ArgumentError("cannot parse " + DB_URL)

    monkeypatch.setattr(docker_entrypoint, "run_startup_checks", fail)
    assert docker_entrypoint.main() == 1
    diagnostic = capsys.readouterr().err
    assert "ArgumentError" in diagnostic and "private" not in diagnostic


def test_cold_postgres_is_sampled_until_ready_without_replaying_work(
    monkeypatch, capsys
):
    from tools import api_postgres_readiness as readiness

    answers = iter([pq.Ping.NO_RESPONSE, pq.Ping.REJECT, pq.Ping.OK])
    samples, delays = [], []

    def ping(conninfo):
        samples.append(conninfo_to_dict(conninfo.decode()))
        return next(answers)

    monkeypatch.setattr(readiness, "ping", ping)
    monkeypatch.setattr(readiness.time, "sleep", delays.append)
    assert readiness.probe(DB_URL) == 0
    assert len(samples) == 3 and delays == [5, 5]
    assert all(
        sample["sslmode"] == "require" and sample["password"] == "private/value"
        for sample in samples
    )
    output = capsys.readouterr().out
    assert output.count("waiting") == 1 and output.count("ready") == 1
    assert "private" not in output


def test_invalid_or_expired_probe_does_not_retry_forever(monkeypatch):
    from tools import api_postgres_readiness as readiness

    monkeypatch.setattr(readiness, "ping", lambda _: pq.Ping.NO_ATTEMPT)
    monkeypatch.setattr(
        readiness.time, "sleep", lambda _: pytest.fail("unnecessary wait")
    )
    assert readiness.probe(DB_URL) != 0
    ticks = iter([0.0, 0.0, 181.0])
    monkeypatch.setattr(readiness.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(readiness, "ping", lambda _: pq.Ping.OK)
    assert readiness.probe(DB_URL) != 0


@pytest.mark.parametrize("mode", ["api", "server"])
def test_api_guard_waits_before_schema_and_enforces_child_timeout(monkeypatch, mode):
    from tools import api_postgres_readiness as readiness

    env = {"FAPAI_RUN_MODE": mode, "FAPAI_DB_URL": DB_URL}
    calls = []

    def run(command, *, input, timeout, **_):
        assert DB_URL.encode() == input and DB_URL not in command
        assert timeout == 180
        calls.append("probe")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(readiness.subprocess, "run", run)
    monkeypatch.setattr(
        docker_entrypoint, "guard_database_schema", lambda _: calls.append("schema")
    )
    docker_entrypoint.run_startup_checks(env)
    assert calls == ["probe", "schema"]

    def hang(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(readiness.subprocess, "run", hang)
    with pytest.raises(RuntimeError, match="PostgreSQL") as exc:
        docker_entrypoint.run_startup_checks(env)
    assert "private" not in str(exc.value)
    assert calls == ["probe", "schema"]


@pytest.mark.parametrize(
    "mode,url", [("api", "sqlite:///:memory:"), ("api", ""), ("detail-worker", DB_URL)]
)
def test_non_postgres_or_non_api_does_not_probe(monkeypatch, mode, url):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("unexpected probe")
    )
    calls = []
    monkeypatch.setattr(docker_entrypoint, "guard_database_schema", calls.append)
    env = {"CROW_RUN_MODE": mode, "CROW_DB_URL": url}
    docker_entrypoint.run_startup_checks(env)
    assert calls == [env]


def test_sigterm_during_wait_does_not_continue_startup(monkeypatch):
    from tools import api_postgres_readiness as readiness

    def terminate(*args, **kwargs):
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        handler(signal.SIGTERM, None)

    monkeypatch.setattr(readiness.subprocess, "run", terminate)
    previous = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        with pytest.raises(SystemExit) as exc:
            readiness.wait_for_api_postgres(DB_URL)
        assert exc.value.code == 128 + signal.SIGTERM
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    finally:
        signal.signal(signal.SIGTERM, previous)
