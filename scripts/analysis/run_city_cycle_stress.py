"""Joint-month stress tests for a locked reversal candidate, without re-fitting."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import accumulate, combinations
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_breadth_trend import DATES
from .city_direction_metrics import hit
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CYCLE_STRESS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "947358c22f292fe4cce7b06809c90eb550c02b5f4dc60a32ba114506fe6485a7"
PRIOR = OUTPUT_ROOT / "city-sustained-turn-20261213-v1.json"
PRIOR_SHA = "3d734ef90871cf744791a0ece752c0932e9a5b05a6890c24e7e07e5ca27e47d9"


def join(proxy: dict, stage: str) -> list[dict]:
    batches = [p[stage]["windows"][-156:] for p in proxy.values()]
    out = []
    for i, group in enumerate(zip(*batches, strict=True)):
        day = add_months(date(2013, 5, 12), i)
        if str(day) != group[0]["origin"] or any(
            w[k] != group[0][k] for k in DATES for w in group
        ):
            raise ValueError("misaligned joint panel")
        cells: dict = {}
        for w in group:
            if (
                cells.keys() & w["cities"].keys()
                or set(HOLDOUT_CITIES) & w["cities"].keys()
            ):
                raise ValueError("overlapping or reserved cities")
            cells.update(w["cities"])
        if len(cells) != 52:
            raise ValueError("expected 52 cities")
        out.append({"origin": str(day), "cities": cells})
    if len(out) != 156:
        raise ValueError("incomplete common period")
    return out


def worst(net: list[int], length: int, two: bool) -> tuple[int, ...]:
    if length <= 0 or len(net) < (2 * length + 6 if two else length + 1):
        raise ValueError("insufficient months")
    prefix = list(accumulate(net, initial=0))
    gains = [prefix[i + length] - prefix[i] for i in range(len(net) - length + 1)]
    if not two:
        return (gains.index(max(gains)),)
    pairs = (
        (i, j) for i, j in combinations(range(len(gains)), 2) if j >= i + length + 6
    )
    return max(pairs, key=lambda p: gains[p[0]] + gains[p[1]])


def breakdown(rows: list[dict], control: str) -> dict:
    net = [
        sum(int(hit(c, "B")) - int(hit(c, control)) for c in w["cities"].values())
        for w in rows
    ]

    def outcome(ids: list[int]) -> dict:
        return paired(
            [c for i in ids for c in rows[i]["cities"].values()], "B", control
        )

    out: dict = {
        "phases": [
            outcome(
                [i for i, w in enumerate(rows) if (int(w["origin"][5:7]) - 1) % 6 == s]
            )
            for s in range(6)
        ]
    }
    for key, length, two in (
        ("one_year", 12, False),
        ("two_years", 24, False),
        ("split", 12, True),
    ):
        starts = worst(net, length, two)
        remain = [
            i for i in range(len(rows)) if not any(j <= i < j + length for j in starts)
        ]
        out[key] = {
            "excluded": [
                [rows[j]["origin"], rows[j + length - 1]["origin"]] for j in starts
            ],
            **outcome(remain),
        }
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in doc["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    result: dict = {}
    for stage in ("initial", "revision"):
        rows = join(doc["publication_proxy"], stage)
        result[stage] = {}
        for name, group in (("all", rows), ("recent", rows[-70:])):
            stats = summarize(group, ("B-Q", "B-T", "B-S"))
            if name == "all" and stats["pairs"] != {
                "B-" + k: v for k, v in doc["common"][stage]["all"].items()
            }:
                raise ValueError("changed common comparison")
            result[stage][name] = {
                **stats,
                "stress": {k: breakdown(group, k) for k in "QTS"},
            }
    return {
        "kind": "resale_cycle_stress_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PRIOR.name: PRIOR_SHA},
        "code_sha256": {
            **doc["code_sha256"],
            "scripts/analysis/run_city_cycle_stress.py": sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
        },
        "retrieval": doc["retrieval"],
        "publication_proxy": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
