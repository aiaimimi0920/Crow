"""Seal the actual pre-release call once, or verify its exact bytes offline."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_shadow_panel import instant, make
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_revision import INITIAL, INITIAL_SHA, SOURCE_CODE, probe
from .run_city_transfer import CUTOFF
from .run_city_transfer_source import frozen
from .run_city_turn_gate import PROTOCOL_SHA, inputs
from .run_city_watch import REVISION, UPDATER_SHA

RECEIPT = OUTPUT_ROOT / "city-forward-20261213-shadow-v1.json"


def build(issued: datetime, pages: list[dict]) -> dict:
    data, hashes, code = inputs()
    _, primary = frozen()
    _verified(INITIAL, INITIAL_SHA)
    for path, digest in {
        **SOURCE_CODE,
        "scripts/analysis/run_city_revision.py": UPDATER_SHA,
    }.items():
        _verified(ROOT / path, digest)
        code[path] = digest
    for module in ("run_city_watch", "city_shadow_panel", "run_city_shadow_panel"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return {
        **make(data, primary, issued, pages),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**hashes, INITIAL.name: INITIAL_SHA},
        "code_sha256": code,
    }


def encode(result: dict) -> bytes:
    return (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode("utf-8")


def verify(digest: str) -> dict:
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("expected recorded shadow SHA-256")
    if (
        RECEIPT.is_symlink()
        or RECEIPT.resolve().parent != OUTPUT_ROOT.resolve()
        or RECEIPT.stat().st_size > 1_000_000
    ):
        raise ValueError("unexpected shadow receipt")
    raw = _verified(RECEIPT, digest)
    receipt = json.loads(raw)
    at = instant(receipt["issued_at"])
    if (
        at > datetime.now(BEIJING)
        or encode(build(at, receipt["directory_pages"])) != raw
    ):
        raise ValueError("shadow call cannot be reproduced")
    return receipt


def record() -> str:
    if (
        datetime.now(BEIJING).date() != CUTOFF
        or REVISION.exists()
        or RECEIPT.is_symlink()
    ):
        raise ValueError("not a fresh pre-release shadow window")
    path = safe_output(str(RECEIPT))
    check = probe()
    if (
        check["status"] != "not_found_in_checked_pages"
        or check["expected_observation"] != "2026-11"
        or check["revision"] is not None
        or check["updater_sha256"] != UPDATER_SHA
    ):
        raise ValueError("do not issue after the new bulletin")
    at = datetime.now(BEIJING)
    raw = encode(build(at, check["pages"]))
    if REVISION.exists() or datetime.now(BEIJING).date() != CUTOFF:
        raise ValueError("shadow window closed during calculation")
    with path.open("xb") as out:
        out.write(raw)
    return sha256(raw).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true")
    mode.add_argument("--verify-sha256")
    args = parser.parse_args()
    digest = record() if args.record else args.verify_sha256
    receipt = verify(digest)
    print(
        RECEIPT,
        digest,
        receipt["issued_at"],
        {k: len(v) for k, v in receipt["panels"].items()},
    )


if __name__ == "__main__":
    main()
