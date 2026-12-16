"""Falsification only: shifted survey signals must never be treated as forecasts."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from itertools import product
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .run_city_cycle_stress import join
from .run_city_household_inflection import PROTOCOL as PARENT_PROTOCOL
from .run_city_magnitude_scale import history
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs

PROTOCOL = PARENT_PROTOCOL.with_name("CITY_HOUSEHOLD_SPECIFICITY_PROTOCOL_20261213.md")
PROTOCOL_SHA = "9f8316b75e1c743dc132c70e2b09386e968e04c9405951b325552afe9c7fe7b3"
LEDGER = OUTPUT_ROOT / "city-household-inflection-20261213-v1.json"
LEDGER_SHA = "27eacc51f22bf0778891bf56a5ad3bb74370fac129ca51f157a1fa1a94f365a3"


def describe(nets: list[int]) -> dict:
    counts = Counter(nets)
    return {
        "actual": nets[0],
        "n": len(nets),
        "equal": counts[nets[0]],
        "better": sum(v > nets[0] for v in nets),
        "histogram": dict(sorted(counts.items())),
    }


def rotations(
    keys: list[int], signals: dict[int, int], effects: dict[int, Counter]
) -> list[int]:
    return [
        sum(effects[k][signals[keys[i - shift]]] for i, k in enumerate(keys))
        for shift in range(len(keys))
    ]


def shifted(ws: list[dict]) -> dict:
    effects: dict[int, Counter] = {}
    signals: dict[int, int] = {}
    for w in ws:
        a = w["lead"]
        q = None
        vote = 0
        if a:
            name = a["reports"][0]
            q = int(name[:4]) * 4 + int(name[-1]) - 1
            for s in (-1, 1):
                if all(v * s > 0 for v in a["quarter_delta"].values()) and all(
                    v * s < 0 for v in a["delta"].values()
                ):
                    vote = s
            if signals.setdefault(q, vote) != vote:
                raise ValueError("inconsistent report")
            effects.setdefault(q, Counter())
        for c in w["cities"].values():
            z = c["forecast_sign"]["Z"]
            u = c["forecast_sign"]["U"]
            eligible = z * u < 0
            if eligible and q is not None:
                effects[q][u] += int(c["observed_sign"] == u) - int(
                    c["observed_sign"] == z
                )
            pct = c["forecast_pct"]
            if pct["B"] != (-pct["Z"] / 2 if eligible and vote == u else pct["Z"]):
                raise ValueError("zero shift failed to reproduce B")
    keys = sorted(signals)
    if not keys:
        raise ValueError("no valid reports")
    seasonal = [
        rotations([q for q in keys if q % 4 == j], signals, effects) or [0]
        for j in range(4)
    ]
    return {
        "reports": len(keys),
        "active": sum(bool(v) for v in signals.values()),
        "rotated": describe(rotations(keys, signals, effects)),
        "seasonal": describe([sum(v) for v in product(*seasonal)]),
        "delayed_net": sum(effects[q][signals.get(q - 1, 0)] for q in keys),
    }


def events(ws: list[dict], calendars: dict) -> list[dict]:
    out = []
    previous: dict[str, date] = {}
    for w in ws:
        for k, c in w["cities"].items():
            if c["forecast_sign"]["B"] == c["forecast_sign"]["Z"]:
                continue
            t = date.fromisoformat(w["origin"])
            end = add_months(t.replace(day=1), 6)
            cal = calendars[k]
            ticks = history(cal, end, cal[end][0], k)
            y = prod(ticks) - 1000**6
            if (
                direction(y) != c["observed_sign"]
                or abs(100 * y / 1000**6 - c["observed_pct"]) > 1e-10
            ):
                raise ValueError("inconsistent event outcome")
            first = k not in previous or add_months(previous[k], 6) <= t
            if first:
                previous[k] = t
            out.append(
                {
                    "origin": str(t),
                    "city": k,
                    "first": first,
                    "large": abs(y) >= 1000**6 // 100,
                    "early": direction(prod(ticks[3:]) - 1000**3),
                    "late": direction(prod(ticks[:3]) - 1000**3),
                    "actual": direction(y),
                    "correct": direction(y) == c["forecast_sign"]["B"],
                }
            )
    return out


def evaluate(p: dict, calendars: dict, start: int) -> dict:
    out = {}
    chosen = []
    for stage in ("initial", "revision"):
        ws = p[stage]["windows"][-start:]
        rows = events(ws, calendars)
        chosen.append({(r["origin"], r["city"]) for r in rows})
        out[stage] = {
            "all": shifted(ws),
            "recent": shifted(ws[-70:]),
            "events": rows,
            "first_net": sum(1 if r["correct"] else -1 for r in rows if r["first"]),
            "large_net": sum(1 if r["correct"] else -1 for r in rows if r["large"]),
            "patterns": dict(Counter(f"{r['early']},{r['late']}" for r in rows)),
        }
    return {
        **out,
        "intersection": len(chosen[0] & chosen[1]),
        "union": len(chosen[0] | chosen[1]),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    for name, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / name, h)
    for name, h in parent["code_sha256"].items():
        _verified(ROOT / name, h)
    meta, _, prices, _ = inputs()
    if meta["retrieval"] != parent["retrieval"]:
        raise ValueError("changed actual clock")
    calendars = {k: v for v in prices.values() for k in v[min(v)][1]}
    proxy = parent["publication_proxy"]
    joint = {}
    for stage in ("initial", "revision"):
        ws = join(proxy, stage)
        for w, p in zip(
            ws, proxy["primary"][stage]["windows"][-len(ws) :], strict=True
        ):
            if w["origin"] != p["origin"]:
                raise ValueError("unmatched report date")
            w["lead"] = p["lead"]
        joint[stage] = {"windows": ws}
    path = "scripts/analysis/run_city_household_specificity.py"
    return {
        **meta,
        "kind": "survey_falsification_only_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], LEDGER.name: LEDGER_SHA},
        "first_retrieval": parent["first_retrieval"],
        "source_sha256": parent["source_sha256"],
        "code_sha256": {
            **parent["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "diagnostic": {
            k: evaluate(g, calendars, 175 if k == "primary" else 156)
            for k, g in {**proxy, "joint": joint}.items()
        },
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
