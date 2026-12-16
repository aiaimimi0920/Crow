"""Run the same read-only inventory locally or via SSH with in-memory modules."""

import argparse
import base64
import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from scripts.analysis.auction_readiness import inventory

ROOT = Path(__file__).resolve().parents[2]
MODULES = (
    "src.analysis.six_month.contracts",
    "src.analysis.six_month.source_records",
    "src.analysis.six_month.community_mapping",
    "src.analysis.six_month.inputs",
    "src.analysis.six_month.dataset",
    "src.analysis.six_month.current_input",
    "scripts.analysis.auction_readiness",
)


def memory_program(
    roots: list[str], observed: str, timeout_seconds: int = 3600
) -> tuple[str, dict]:
    sources = {}
    for module in MODULES:
        path = ROOT / (module.replace(".", "/") + ".py")
        sources[module] = path.read_text(encoding="utf-8")
    package = base64.b64encode(
        json.dumps(
            {
                "sources": sources,
                "roots": roots,
                "observed": observed,
                "timeout_seconds": timeout_seconds,
            },
            ensure_ascii=False,
        ).encode("utf-8")
    ).decode("ascii")
    program = f"""
import base64, json, os, signal, sys, types
from datetime import date
from pathlib import Path
sys.dont_write_bytecode = True
payload = json.loads(base64.b64decode("{package}"))
def expired(signum, frame):
    raise TimeoutError("read-only inventory time budget exhausted")
if hasattr(signal, "SIGALRM"):
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(payload["timeout_seconds"])
print(json.dumps({{"audit_pid": os.getpid()}}), file=sys.stderr, flush=True)
for name in ("src", "src.analysis", "src.analysis.six_month", "scripts", "scripts.analysis"):
    module = types.ModuleType(name)
    module.__path__ = []
    sys.modules[name] = module
for name, content in payload["sources"].items():
    module = types.ModuleType(name)
    module.__package__ = name.rpartition(".")[0]
    sys.modules[name] = module
    exec(compile(content, "<in-memory:" + name + ">", "exec"), module.__dict__)
from scripts.analysis.auction_readiness import inventory
def progress(value):
    print(json.dumps(value), file=sys.stderr, flush=True)
report = inventory([Path(p) for p in payload["roots"]], date.fromisoformat(payload["observed"]), progress)
print(json.dumps(report, ensure_ascii=False))
"""
    return program, {
        module: sha256(source.encode("utf-8")).hexdigest()
        for module, source in sources.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True)
    parser.add_argument("--source-name", required=True)
    parser.add_argument("--ssh")
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts" / "analysis"):
        raise ValueError("report must be written under project artifacts/analysis")
    if output.exists():
        raise FileExistsError("refusing to overwrite an existing report")
    if args.timeout_seconds < 60:
        raise ValueError("timeout must allow at least 60 seconds")
    started = datetime.now(timezone(timedelta(hours=8)))
    runner_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    program, hashes = memory_program(
        args.root, str(started.date()), args.timeout_seconds - 30
    )
    if args.ssh:
        # communicate() supplies a finite input and closes stdin; no shell pipe/EOF wait.
        completed = subprocess.run(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=10",
                args.ssh,
                "python3 -B -c \"exec(__import__('sys').stdin.read())\"",
            ],
            input=program,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            timeout=args.timeout_seconds,
            check=True,
        )
        report = json.loads(completed.stdout)
    else:
        report = inventory(
            [Path(p).absolute() for p in args.root],
            date.fromisoformat(str(started.date())),
        )
    report["execution"] = {
        "source_name": args.source_name,
        "transport": "ssh_in_memory_no_remote_files" if args.ssh else "local_reader",
        "ssh_alias": args.ssh,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(started.tzinfo).isoformat(),
        "module_sha256": hashes,
        "runner_sha256": runner_hash,
        "command_argv": sys.argv,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(
        json.dumps(
            {
                "output": str(output),
                "status": report["status"],
                "counts": report["counts"],
                "latest_month": report["latest_observed_trade_month"],
                "preview_unique_rows": report["preview_unique_rows"],
                "current_feature_candidate_count": report[
                    "current_feature_candidate_count"
                ],
                "duplicates": report["source_local_duplicates"],
                "errors": report["errors"],
            },
            ensure_ascii=False,
        )
    )
    if report["errors"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
