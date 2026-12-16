"""Exact city-stream swaps for the locked absorption study. No refitting."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from datetime import date
from hashlib import sha256
from itertools import permutations
from math import fsum, prod
from pathlib import Path
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_five_panels import load_inputs
from .city_rolling import EPSILON_PP
from .city_weekly_turnover import CITIES
from .run_city_regime import _verified
from .run_city_volume_absorption import EXTRA, EXTRA_SHA, SOURCE, SOURCE_SHA
from .run_city_weekly_turnover import DOCS, focus

PROTOCOL = DOCS / "CITY_VOLUME_PLACEBO_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4820fc2c2e11ff3012c632b4339e7741fed5ed229438d8dc5c5fea600c91a848"
PRIOR = OUTPUT_ROOT / "city-volume-absorption-20261213-v1.json"
PRIOR_SHA = "767920fbacefc49a51c86d64fd74ba99dbdace82c8fdbe4b7ab302badaefde02"
MAPPING = tuple(permutations(CITIES))
Flow = tuple[float, float, float]


def flow(c: dict) -> Flow | None:
    v = c["volume"]
    if v is None or c["previous_week"] is None:
        return None
    return v["week"], c["previous_week"], v["year"]


def peers(city: str, flows: Mapping[str, Flow | None]) -> Flow | None:
    usable = [v for k, v in flows.items() if k != city and v is not None]
    if len(usable) < 3:
        return None
    w, lag, year = zip(*usable, strict=True)
    return median(w), median(lag), median(year)


def flip(d: float, v: Flow | None) -> bool:
    if v is None:
        return False
    w, lag, year = v
    return (
        w * d < 0 and lag * d < 0 and year * d > 0 and abs(w) + abs(lag) > 2 * abs(year)
    )


def project(w: dict, calendars: dict, complete: bool) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, lag) for lag in range(-11, 1)]
    flows = {k: flow(w["cities"][k]) for k in CITIES}
    enabled = not complete or all(flows.values())
    calls = {}
    for city, c in w["cities"].items():
        cal = calendars[city]
        if any(str(cal[i][0]) > w["issued_on"] for i in months):
            raise ValueError("unavailable price input")
        values = [cal[i][1][city] * 10 for i in months]
        if any(v != round(v) or v <= 0 for v in values):
            raise ValueError("invalid price precision")
        ticks = [round(v) for v in values]
        d = c["forecast_pct"]["D"]
        price = (prod(ticks[-3:]) - 1000**3) * d > 0 and (
            prod(ticks[6:]) - prod(ticks[:6])
        ) * d > 0
        own = flows[city] is not None
        votes = {k: flip(d, v) for k, v in flows.items()}
        votes.update(price=own, peers=own and flip(d, peers(city, flows)))
        pct = {
            k: -d / 2 if enabled and price and yes else d for k, yes in votes.items()
        }
        expected = c["forecast_pct"]["B"] if enabled else d
        if pct[city] != expected:
            raise ValueError("changed absorption call")
        calls[city] = {"D": d, **pct}
    return calls


def compare(calls: dict, c: dict) -> dict:
    d, actual = calls["D"], c["observed_pct"]

    def delta(v: float) -> tuple[int, float]:
        net = int(direction(v) == direction(actual)) - int(
            direction(d) == direction(actual)
        )
        return net, abs(v - actual) - abs(d - actual)

    return {k: delta(v) for k, v in calls.items()}


def totals(values: list[tuple[int, float]], n: int) -> dict:
    return {
        "net": sum(x for x, _ in values),
        "mae_delta_pp": fsum(y for _, y in values) / n,
    }


def distribution(outcomes: list[dict], own: dict) -> dict:
    at_least = [o for o in outcomes if o["net"] >= own["net"]]
    return {
        "n": len(outcomes),
        "min": min(o["net"] for o in outcomes),
        "max": max(o["net"] for o in outcomes),
        "at_least": len(at_least),
        "both": sum(
            o["mae_delta_pp"] <= own["mae_delta_pp"] + EPSILON_PP for o in at_least
        ),
    }


def audit(rows: list[dict]) -> dict:
    n = len(rows) * len(CITIES)
    table = {
        city: {
            donor: totals([r[city][donor] for r in rows], n)
            for donor in (*CITIES, "price", "peers")
        }
        for city in CITIES
    }

    def combine(mapping: tuple[str, ...]) -> dict:
        entries = [table[k][v] for k, v in zip(CITIES, mapping, strict=True)]
        return {
            "net": sum(e["net"] for e in entries),
            "mae_delta_pp": fsum(e["mae_delta_pp"] for e in entries),
        }

    own = combine(CITIES)
    all_swaps = [combine(mapping) for mapping in MAPPING]
    swapped = [
        o
        for mapping, o in zip(MAPPING, all_swaps, strict=True)
        if all(k != v for k, v in zip(CITIES, mapping, strict=True))
    ]
    price, others = (combine((k,) * len(CITIES)) for k in ("price", "peers"))
    omitted = {k: own["net"] - table[k][k]["net"] for k in CITIES}
    deranged = distribution(swapped, own)
    distinct = own["net"] > 0 and not deranged["at_least"]
    return {
        "n": n,
        "own": own,
        "price": price,
        "peers": others,
        "matrix_contributions": table,
        "omit_target": omitted,
        "all_mappings": distribution(all_swaps, own),
        "deranged": deranged,
        "distinct": distinct,
        "passes_controls": distinct
        and min(omitted.values()) > 0
        and own["net"] > max(price["net"], others["net"]),
    }


def study(ws: list[dict], calendars: dict, complete: bool) -> dict:
    calls = [project(w, calendars, complete) for w in ws]
    rows = [
        {k: compare(call[k], w["cities"][k]) for k in CITIES}
        for call, w in zip(calls, ws, strict=True)
    ]
    full = audit(rows)
    omitted = audit(
        [r for w, r in zip(ws, rows, strict=True) if w["origin"][:4] != "2024"]
    )
    return {
        "complete_months": sum(all(flow(c) for c in w["cities"].values()) for w in ws),
        "all": full,
        "omit_2024": omitted,
        "passed": full["passes_controls"] and omitted["distinct"],
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(SOURCE, SOURCE_SHA)
    _verified(EXTRA, EXTRA_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, _, prices, _, _ = load_inputs()
    if meta["retrieval"] != old["retrieval"]:
        raise ValueError("changed retrieval clock")
    history = old["publication_proxy"]
    calendars = {
        city: prices[name]
        for name, group in history.items()
        for city in group["initial"]["windows"][0]["cities"]
        if city in CITIES
    }
    results = {}
    for stage in ("initial", "revision"):
        for edition, ws in (
            ("latest", focus(history, stage)),
            ("first", old["alternate"][stage]["windows"]),
        ):
            for mode in ("original", "complete"):
                results[f"{edition}_{stage}_{mode}"] = study(
                    ws, calendars, mode == "complete"
                )
    return {
        "kind": "resale_volume_placebo_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            **old["code_sha256"],
            "scripts/analysis/run_city_volume_placebo.py": sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
        },
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "source_sha256": SOURCE_SHA,
        "extra_sha256": EXTRA_SHA,
        "retrieval": old["retrieval"],
        "publication_proxy": results,
        "passed": all(g["passed"] for g in results.values()),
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
