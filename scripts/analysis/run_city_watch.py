"""Read the pinned initial risk flags and, only by receipt digest, an actual later revision."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_direction import records
from .city_review import signals
from .city_season import predict
from .market_release_2026 import BEIJING
from .run_city_precision import AS_OF
from .run_city_regime import _verified
from .run_city_revision import (
    INITIAL,
    INITIAL_SHA,
    PREVIOUS,
    PREVIOUS_SHA,
    SOURCE_CODE,
    revise,
    shadow_pivot,
)

REVIEW = OUTPUT_ROOT / "city-review-20261212-v1.json"
REVIEW_SHA = "ff9137e5d329ac98fd1dfc3d5935db79b51e1ffe1bcb7c7786cb956403ddc2dd"
REVISION = OUTPUT_ROOT / "city-forward-20261212-revision-v1.json"
UPDATER_SHA = "b3a3a7d68a671bd80c7042faeb76f1e94c0785e841a4858389e0901f5897f32c"


def _read_receipt(path: Path, digest: str) -> dict:
    if re.fullmatch("[0-9a-f]{64}", digest) is None:
        raise ValueError("expected SHA-256 of recorded revision")
    if path.resolve().parent != OUTPUT_ROOT.resolve() or not path.is_file():
        raise ValueError("missing or unexpected receipt path")
    with path.open("rb") as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000 or sha256(raw).hexdigest() != digest:
        raise ValueError("unexpected revision bytes")
    result = json.loads(raw)
    if not isinstance(result, dict) or not isinstance(result.get("revision"), dict):
        raise TypeError("missing revision")
    saved = result["revision"]
    if not isinstance(saved.get("revised_at"), str) or not isinstance(
        saved.get("source"), dict
    ):
        raise TypeError("invalid revision header")
    return result


def later(sources: list[dict], original: dict, receipt: dict, now: datetime) -> dict:
    expected = {
        "kind": "city_forward_revision_v1",
        "status": "updated",
        "clock": "retrieval",
        "expected_observation": "2026-11",
        "initial_sha256": INITIAL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "updater_sha256": UPDATER_SHA,
        "source_code_sha256": SOURCE_CODE,
        "verified_forecast_accuracy": None,
    }
    if any(k not in receipt or receipt[k] != v for k, v in expected.items()):
        raise ValueError("not a verified same-study revision")
    saved = receipt["revision"]
    at = datetime.fromisoformat(saved["revised_at"])
    if at.tzinfo is None or now.tzinfo is None or at > now:
        raise ValueError("future or undated revision")
    refreshed = revise(AS_OF, sources, original, saved["source"], at)
    if refreshed != saved or receipt.get("shadow_pivot") != shadow_pivot(
        original, sources[-1], refreshed
    ):
        raise ValueError("changed recorded revision")
    day = at.astimezone(BEIJING).date()
    rows = records([*sources, saved["source"]], day)
    update = predict(rows, AS_OF, day, "retrieval")
    flags = signals(rows, update, "retrieval")
    for city, c in flags.items():
        ref = refreshed["cities"][city]
        if (
            ref["updated_pct"] != c["baseline_pct"]
            or ref["updated_warning"] != c["warning"]
        ):
            raise ValueError("changed update during observation")
    return {
        "revised_at": saved["revised_at"],
        "last_observation": update["last_observation"],
        "target_month": update["target_month"],
        "cities": flags,
        "accuracy": None,
    }


def watch(digest: str | None) -> dict:
    review = json.loads(_verified(REVIEW, REVIEW_SHA))
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    initial = json.loads(_verified(INITIAL, INITIAL_SHA))
    _verified(ROOT / "scripts/analysis/run_city_revision.py", UPDATER_SHA)
    for stamps in (review["code_sha256"], initial["code_sha256"], SOURCE_CODE):
        for name, expected in stamps.items():
            _verified(ROOT / name, expected)
    if not review["decision"]["retain_observation"]:
        raise ValueError("season flag did not meet observation criteria")
    name = "city-season-20261212-v1.json"
    season = json.loads(_verified(OUTPUT_ROOT / name, review["inputs"][name]))
    for filename, expected in season["code_sha256"].items():
        _verified(ROOT / filename, expected)
    sources = prior["sources"]
    rows = records(sources, AS_OF)
    pred = predict(rows, AS_OF, AS_OF, "retrieval")
    flags = signals(rows, pred, "retrieval")
    if flags != review["forward"]["cities"]:
        raise ValueError("initial risk flags differ")
    updated = None
    if digest is not None:
        receipt = _read_receipt(REVISION, digest)
        updated = later(sources, initial["forward"], receipt, datetime.now(BEIJING))
    return {
        "kind": "four_city_review_only_v1",
        "mode": "recorded_update" if updated else "initial_only",
        "review_sha256": REVIEW_SHA,
        "revision_sha256": digest,
        "origin": str(AS_OF),
        "target_month": pred["target_month"],
        "clock": "retrieval",
        "initial": flags,
        "revision": updated,
        "accuracy": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--revision-sha256", help="SHA-256 printed by run_city_revision --record"
    )
    print(
        json.dumps(
            watch(parser.parse_args().revision_sha256),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
