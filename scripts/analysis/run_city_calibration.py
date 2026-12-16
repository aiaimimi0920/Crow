"""Reproduce the dated four-city, two-schedule calibration study offline."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_calibration import FEATURES, MIN_ORIGINS, PENALTY
from .city_calibration_metrics import decision, evaluate
from .city_calibration_panel import calendar, preview, replay
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_rolling import Bulletin, Clock
from .run_city_bridge import EXTRA, EXTRA_SHA, SEGMENTS
from .run_city_pivot import FILES
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CALIBRATION_PROTOCOL_20261212.md"
PROTOCOL_SHA = "15bbc50b97005a7d337be9b870fe5355b9a93bd7f35be7f9b797fa04b19ef53c"
INPUTS = {
    "money": (
        OUTPUT_ROOT / "city-liquidity-20261212-v1.json",
        "911c0b060c60e50116466ebd1e092e9e287dfb8941fc0ca2da8dc80363946bb6",
    ),
    "review": (
        OUTPUT_ROOT / "city-review-20261212-v1.json",
        "ff9137e5d329ac98fd1dfc3d5935db79b51e1ffe1bcb7c7786cb956403ddc2dd",
    ),
    "extra": (EXTRA, EXTRA_SHA),
    **{k: FILES[k] for k in ("primary", "early", "recent")},
}


def compare(
    rows: list[Bulletin], frozen: dict, review: dict, clock: Clock, *, aggregate: bool
) -> dict:
    cal = calendar(rows, clock)
    n = (172 if aggregate else 134) if clock == "publication_proxy" else 0
    result = {}
    for stage in STAGES:
        ref = frozen[stage]
        if len(ref["windows"]) != n:
            raise ValueError("unexpected historical origin count")
        ws = replay(cal, ref["windows"], review["windows"], stage, AS_OF)
        report = evaluate(ws, aggregate)
        for key in ("all", "recent"):
            if (
                ref[key]["overall"]["initial"] != report[key]["overall"]["initial"]
                or ref[key]["pivot"] != report[key]["pivot"]
            ):
                raise ValueError("changed historical controls")
        result[stage] = report
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    data = {k: json.loads(_verified(p, h)) for k, (p, h) in INPUTS.items()}
    for key in ("money", "review"):
        for name, digest in data[key]["code_sha256"].items():
            _verified(ROOT / name, digest)
        for k in ("extra", "primary", "early", "recent"):
            path, digest = INPUTS[k]
            if data[key]["inputs"][path.name] != digest:
                raise ValueError("different price inputs")
    rows = records(data["primary"]["sources"], AS_OF)
    sources = [s for k in ("extra", "early", "recent") for s in data[k]["sources"]]
    sizes = {
        band: [
            row
            for lo, hi in SEGMENTS
            for row in records(
                [
                    {**s, "city_indices": s["bands"][band]}
                    for s in sources
                    if lo <= s["observation_month"] <= hi
                ],
                AS_OF,
            )
        ]
        for band in BANDS
    }

    def study(clock: Clock) -> dict:
        a, b = data["money"][clock], data["review"][clock]
        return {
            "aggregate": compare(
                rows, a["aggregate"], b["aggregate"], clock, aggregate=True
            ),
            "sizes": {
                band: compare(
                    group, a["sizes"][band], b["sizes"][band], clock, aggregate=False
                )
                for band, group in sizes.items()
            },
        }

    strict = study("retrieval")
    now = preview(
        rows,
        data["money"]["forward"],
        data["review"]["forward"],
        AS_OF,
    )
    proxy = study("publication_proxy")
    scripts = (
        "run_city_calibration",
        "city_calibration",
        "city_calibration_panel",
        "city_calibration_metrics",
        "city_breadth_metrics",
        "city_direction_metrics",
        "city_credit_metrics",
        "city_decay_stability",
        "city_reversal_metrics",
        "city_direction",
        "city_rolling",
    )
    return {
        "kind": "four_city_expanding_calibration_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "as_of_beijing_day_end": str(AS_OF),
        "inputs": {p.name: h for p, h in INPUTS.values()},
        "code_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in [
                *(f"scripts/analysis/{s}.py" for s in scripts),
                "src/analysis/six_month/contracts.py",
            ]
        },
        "numpy_version": np.__version__,
        "features": FEATURES,
        "minimum_origins": MIN_ORIGINS,
        "penalty": PENALTY,
        "seed": SEED,
        "draws": DRAWS,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": strict,
        "publication_proxy": proxy,
        "decision": decision(proxy),
        "forward": now,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
