"""Acquire the 24 earlier NBS table 2 receipts for out-of-period diagnostics."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from ssl import SSLEOFError
from urllib.error import URLError

from src.analysis.six_month.__main__ import safe_output
from src.analysis.six_month.contracts import add_months

from .city_history import snapshot_path
from .market_release_2026 import decode_releases, fetch_snapshot

# Migrated URLs. The release time always comes from the actual bulletin.
PAGE_IDS = (
    1900592,
    1900637,
    1900652,
    1900677,
    1900732,
    1900751,
    1900778,
    1900818,
    1900845,
    1900879,
    1900906,
    1900930,
    1900962,
    1900997,
    1901022,
    1901044,
    1901096,
    1901135,
    1901152,
    1901188,
    1901215,
    1901260,
    1901276,
    1901302,
)
SOURCES = {
    str(add_months(date(2019, 12, 1), i))[
        :7
    ]: f"https://www.stats.gov.cn/sj/zxfb/202302/t20230203_{page}.html"
    for i, page in enumerate(PAGE_IDS)
}


def _get(month: str, url: str) -> dict:
    try:
        return fetch_snapshot(month, url)
    except URLError as exc:
        # Only a transient EOF during HTTPS transport gets one extra GET.
        # Certificate failures, notices, redirects and bad data stop immediately.
        if not isinstance(exc.reason, SSLEOFError):
            raise
        return fetch_snapshot(month, url)


def archive(
    directory: Path, *, fetch: bool = False
) -> tuple[list[dict], dict[str, str]]:
    snapshots = []
    hashes = {}
    for month, url in SOURCES.items():
        path = snapshot_path(directory, month)
        if fetch and not path.exists():
            try:
                payload = _get(month, url)
                decode_releases({month: url}, [payload])
            except (ValueError, OSError) as exc:
                raise RuntimeError(
                    f"stopped at {month}; earlier receipts retained"
                ) from exc
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)
            with safe_output(str(path)).open(
                "x", encoding="utf-8", newline="\n"
            ) as out:
                out.write(data + "\n")
        raw = path.read_bytes()
        snapshot = json.loads(raw)
        decode_releases({month: url}, [snapshot])
        snapshots.append(snapshot)
        hashes[path.name] = sha256(raw).hexdigest()
    if len({s["snapshot_sha256"] for s in snapshots}) != len(snapshots):
        raise ValueError("duplicate HTML receipt across observation months")
    return snapshots, hashes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--directory", type=Path, required=True)
    rows, hashes = archive(parser.parse_args().directory, fetch=True)
    print(
        "verified",
        len(rows),
        "manifest",
        sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
    )


if __name__ == "__main__":
    main()
