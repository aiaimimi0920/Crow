"""Exercise the NAS shell workflow on disposable files, never a real database."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def workflow(tmp_path):
    root = Path(__file__).resolve().parents[2]
    git = shutil.which("git")
    bash = (
        (Path(git).resolve().parents[1] / "bin/bash.exe")
        if os.name == "nt" and git
        else shutil.which("bash")
    )
    if os.name == "nt" and git and not bash.is_file():
        # A Scoop shim is not under Git's installation directory.
        exec_path = subprocess.check_output([git, "--exec-path"], text=True).strip()
        bash = Path(exec_path).parents[2] / "bin/bash.exe"
    if not bash or not Path(bash).is_file():
        pytest.skip("Bash unavailable")
    nas = tmp_path / "nas"
    backups = nas / "backups/postgres"
    scheduled = backups / "scheduled"
    scheduled.mkdir(parents=True)
    tools = tmp_path / "bin"
    tools.mkdir()

    # Prefer these fixtures even on hosts with live Docker or PostgreSQL installed.
    fakes = {
        "docker": "exit 1",
        "pg_dump": 'head -c 2048 /dev/zero > "${!#}"',
        "pg_restore": "printf '%s\\n' 1 2 3 4 5",
    }
    if os.name == "nt":
        fakes["flock"] = "exit 0"  # Git Bash does not ship Linux flock.
    for name, body in fakes.items():
        path = tools / name
        path.write_text(
            "#!/usr/bin/env bash\n" + body + "\n", encoding="utf-8", newline="\n"
        )
        path.chmod(0o700)
    legacy = backups / "fapaifang-20000101-000000.dump"
    legacy.write_bytes(b"rollback" * 150)
    for day in range(1, 7):
        (scheduled / f"fapaifang-2000010{day}-000000.dump").write_bytes(bytes(1100))
    env = dict(
        os.environ,
        CROW_NAS_DATA_ROOT=nas.as_posix(),
        CROW_NAS_ENV_FILE=(tmp_path / "absent.env").as_posix(),
        PATH=str(tools) + os.pathsep + os.environ["PATH"],
    )

    def run(script, *args, **options):
        return subprocess.run(
            [bash, (root / "scripts" / script).as_posix(), *args],
            env={**env, **options},
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )

    return run, scheduled, legacy


def test_rotation_preserves_rollback_and_check_requires_the_published_copy(workflow):
    run, scheduled, legacy = workflow
    backup = run("backup-nas-postgres.sh")
    assert backup.returncode == 0, backup.stderr
    assert legacy.read_bytes() == b"rollback" * 150
    check = "check-nas-postgres-backup-health.sh"
    good = run(check)
    assert good.returncode == 0, good.stderr
    data = json.loads(good.stdout)
    assert data["retained_backups"] == 4 and data["pruned_backups"] == 3
    target = scheduled / data["latest_backup_file"]
    target.write_bytes(bytes(1024))
    bad = run(check)
    assert (
        bad.returncode == 1
        and json.loads(bad.stdout)["reason"] == "backup_file_mismatch"
    )


DOCKER = r"""#!/usr/bin/env bash
set -eu
[[ ! -e /proc/$$/fd/9 ]] || exit 87
[[ "$*" != *fixture-password* ]] || exit 88
if [[ "$1" == inspect ]]; then
    if [[ "$FAIL" == inspect ]]; then exit 124; fi
    echo true
    exit 0
fi
[[ "$1" == exec && "$*" == *"timeout --kill-after=15s "* ]] || exit 89
if [[ "$*" == *pg_dump* ]]; then
    [[ "$2" == -e && "$3" == PGPASSWORD && "$PGPASSWORD" == fixture-password ]] || exit 90
    head -c 2048 /dev/zero
    if [[ "$FAIL" == dump ]]; then exit 124; fi
elif [[ "$*" == *pg_restore* ]]; then
    [[ "$2" == -i && "$(wc -c)" -eq 2048 ]] || exit 91
    printf '%s\n' 1 2 3 4 5
    if [[ "$FAIL" == toc ]]; then exit 124; fi
else
    exit 92
fi
"""


@pytest.mark.parametrize("stage", ["", "inspect", "dump", "toc"])
def test_docker_stream_and_failure_preserve_existing_backups(workflow, tmp_path, stage):
    run, scheduled, _ = workflow
    (tmp_path / "bin/docker").write_text(DOCKER, encoding="utf-8", newline="\n")
    marker = tmp_path / "nas/datas/postgres-backup-status.json"
    marker.parent.mkdir()
    marker.write_bytes(b"previous receipt")
    result = run(
        "backup-nas-postgres.sh",
        "--no-prune",
        CROW_POSTGRES_PASSWORD="fixture-password",
        FAIL=stage,
    )
    assert "fixture-password" not in result.stderr + result.stdout
    assert not list(scheduled.glob("*.tmp"))
    assert len(list(scheduled.glob("fapaifang-2000*.dump"))) == 6
    if stage:
        assert result.returncode == 124, result.stderr
        assert f"stage={stage} failed exit_code=124" in result.stderr
        assert marker.read_bytes() == b"previous receipt"
        assert len(list(scheduled.glob("*.dump"))) == 6
    else:
        assert result.returncode == 0, result.stderr
        receipt = json.loads(marker.read_text(encoding="utf-8"))
        assert receipt["pruned_backups"] == 0 and receipt["retained_backups"] == 7
        assert (scheduled / receipt["latest_backup_file"]).read_bytes() == bytes(2048)


def test_stuck_dump_times_out_without_publishing(workflow, tmp_path):
    run, scheduled, _ = workflow
    (tmp_path / "bin/pg_dump").write_text(
        "#!/usr/bin/env bash\nexec sleep 60\n", encoding="utf-8", newline="\n"
    )
    result = run("backup-nas-postgres.sh", CROW_BACKUP_TIMEOUT_SECONDS="1")
    assert result.returncode == 124, result.stderr
    assert "stage=dump failed exit_code=124" in result.stderr
    assert not list(scheduled.glob("*.tmp"))
    assert not (tmp_path / "nas/datas/postgres-backup-status.json").exists()


@pytest.mark.parametrize("duration", ["0", "-1", "7201", "1;echo bad"])
def test_invalid_stage_budget_is_rejected(workflow, duration):
    run, _, _ = workflow
    result = run("backup-nas-postgres.sh", CROW_BACKUP_TIMEOUT_SECONDS=duration)
    assert result.returncode == 2
    assert "Backup stage timeout" in result.stderr
