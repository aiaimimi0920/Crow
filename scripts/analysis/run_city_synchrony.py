"""Reproduce the contemporaneous turn study including newly eligible early months."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_rolling import Bulletin, Clock
from .city_synchrony import decision, evaluate, expand, forward
from .run_city_bridge import SEGMENTS
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SYNCHRONY_PROTOCOL_20261212.md"
PROTOCOL_SHA = "612700cb535efc75d2e0a19dc40267ade1de4e718cd91eb29a1c5fb137301b2e"
PRIOR = OUTPUT_ROOT / "city-calibration-20261212-v1.json"
PRIOR_SHA = "d2210af4a9f85a891b7147d35216a432abff21dde1b245ec80d85fcd2763ccda"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    for name, digest in prior["code_sha256"].items():
        _verified(ROOT / name, digest)
    data = {}
    hashes = {PRIOR.name: PRIOR_SHA}
    for k in ("primary", "extra", "early", "recent"):
        path, digest = INPUTS[k]
        if digest != prior["inputs"][path.name]:
            raise ValueError("different source snapshots")
        data[k] = json.loads(_verified(path, digest))["sources"]
        hashes[path.name] = digest
    rows = records(data["primary"], AS_OF)
    sizes = {
        band: [
            records(
                [
                    {**s, "city_indices": s["bands"][band]}
                    for k in ("extra", "early", "recent")
                    for s in data[k]
                    if lo <= s["observation_month"] <= hi
                ],
                AS_OF,
            )
            for lo, hi in SEGMENTS
        ]
        for band in BANDS
    }

    def study(clock: Clock) -> dict:
        ref = prior[clock]

        def panel(parts: list[list[Bulletin]], old: dict, aggregate: bool) -> dict:
            ws = expand(parts, old, clock, AS_OF)
            n = (175 if aggregate else 140) if clock == "publication_proxy" else 0
            if any(len(s) != n for s in ws.values()):
                raise ValueError("unexpected expanded calendar")
            return {k: evaluate(s, aggregate) for k, s in ws.items()}

        return {
            "aggregate": panel([rows], ref["aggregate"], True),
            "sizes": {k: panel(v, ref["sizes"][k], False) for k, v in sizes.items()},
        }

    proxy = study("publication_proxy")
    scripts = (
        "run_city_synchrony",
        "city_synchrony",
        "city_breadth",
        "run_city_pivot",
        "city_liquidity_metrics",
        "run_city_bridge",
        "city_breadth_source",
    )
    return {
        "kind": "four_city_monthly_synchrony_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "as_of_beijing_day_end": str(AS_OF),
        "inputs": hashes,
        "code_sha256": {
            **prior["code_sha256"],
            **{
                name: sha256((ROOT / name).read_bytes()).hexdigest()
                for name in (f"scripts/analysis/{s}.py" for s in scripts)
            },
        },
        "seed": SEED,
        "draws": DRAWS,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": study("retrieval"),
        "publication_proxy": proxy,
        "decision": decision(proxy),
        "forward": forward(rows, AS_OF, prior["forward"]),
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
