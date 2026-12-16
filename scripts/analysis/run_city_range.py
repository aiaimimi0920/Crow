"""Filter reversals with the midpoint of the visible six-return price range."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_path_match import checks
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RANGE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "28bec95ad692629100409d5cb6f9881bade2b2e0a5bf417a0ef52580047a3104"
EPISODES = {
    "down_2014": ("2014-01", "2014-06"),
    "up_2014": ("2014-12", "2015-05"),
    "down_2021": ("2021-05", "2021-10"),
    "bounce": ("2023-04", "2023-06"),
}


def position(values: list[float]) -> dict:
    if len(values) != 6:
        raise ValueError("six returns required")
    # Keep every price on the same integer grid, including the starting price.
    path = [1000**6]
    for v in values:
        tick = round(v * 10)
        if tick <= 0 or v * 10 != tick:
            raise ValueError("expected positive one-decimal index")
        path.append(path[-1] // 1000 * tick)
    gap = 2 * path[-1] - min(path) - max(path)
    return {"mid": direction(gap), "change": direction(path[-1] - path[0])}


def signals(cal: Calendar, cities: tuple[str, ...], m: date, at: date) -> dict:
    months = [add_months(m, i) for i in range(-5, 1)]
    if months[0] < min(cal):
        return {}
    for h in months:
        day, row = cal[h]
        if day > at or row.keys() != set(cities):
            raise ValueError("unavailable price range or changed cities")
    return {k: position([cal[h][1][k] for h in months]) for k in cities}


def majority(rows: dict) -> dict:
    if not rows:
        return {}
    if set(rows) != set(BASKET):
        raise ValueError("incomplete reference basket")
    result = {}
    for key in ("mid", "change"):
        sides = [r[key] for r in rows.values()]
        result[key] = int(sides.count(1) > 8) - int(sides.count(-1) > 8)
    return result


def decide(old: dict, local: dict, market: dict, votes: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    side = direction(q)
    protected = bool(side and sum(votes[k] == side for k in "SWC") >= 2)
    flags = dict.fromkeys("BTSMN", False)
    if side and local and market:
        here, there = (s["mid"] == -side for s in (local, market))
        flags = {
            "B": here and there and not protected,
            "T": here and there,
            "S": there and not protected,
            "M": here and not protected,
            "N": local["change"] == market["change"] == -side and not protected,
        }
    pct.update({k: -q / 2 if v else q for k, v in flags.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "local": local,
        "protected": protected,
    }


def project(cal: Calendar, ref: Calendar, stage: str, w: dict, finance: dict) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    m = add_months(base, -GAP[stage])
    if (
        any(w[k] != finance[k] for k in DATES)
        or str(m)[:7] != w["reference_month"]
        or origin.day != 12
        or not origin <= at < add_months(base, 1)
        or at != (origin if stage == "initial" else cal[m][0])
        or str(add_months(base, 6))[:7] != w["target_month"]
    ):
        raise ValueError("misaligned range clock")
    votes = finance["votes"]
    local = signals(cal, tuple(w["cities"]), m, at)
    market = majority(signals(ref, BASKET, m, at))
    cells = {
        k: decide(c["forecast_pct"], local.get(k, {}), market, votes)
        for k, c in w["cities"].items()
    }
    return {
        **{k: w[k] for k in DATES},
        "votes": votes,
        "market": market,
        "cities": cells,
    }


def diagnostics(rows: list[dict]) -> dict:
    groups: dict[str, list] = {
        k: []
        for k in (
            *EPISODES,
            "outside_years",
            "turn_up",
            "turn_down",
            "protected",
            "to_up",
            "to_down",
        )
    }
    prev: dict[str, int] = {}
    for w in rows:
        month = w["origin"][:7]
        cells = w["cities"]
        for key, (a, b) in EPISODES.items():
            if a <= month <= b:
                groups[key].extend(cells.values())
        if month[:4] not in ("2021", "2023"):
            groups["outside_years"].extend(cells.values())
        for city, c in cells.items():
            s = c["forecast_sign"]
            y = c["observed_sign"]
            if prev.get(city, 0) * y < 0:
                groups["turn_up" if y > 0 else "turn_down"].append(c)
            prev[city] = y
            if s["B"] != s["Q"]:
                groups["to_up" if s["B"] > 0 else "to_down"].append(c)
            if s["T"] != s["B"]:
                groups["protected"].append(c)
    return {
        k: paired(cs, "B", "T" if k == "protected" else "Q") for k, cs in groups.items()
    }


def evaluate(
    cal: Calendar, ref: Calendar, stage: str, prior: dict, votes: dict
) -> dict:
    windows = prior["windows"]
    calls = [project(cal, ref, stage, w, votes[w["origin"]]) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    result: dict = {"windows": rows, "diagnostics": diagnostics(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed baseline")
        result[key] = stats
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, old, votes = load_inputs()
    meta["code_sha256"]["scripts/analysis/run_city_range.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    shared: dict[tuple[str, str], dict] = {}
    for name, stages in old.items():
        panel = {
            k: evaluate(prices[name], ref, k, g, votes[k]) for k, g in stages.items()
        }
        for stage, group in panel.items():
            for w in group["windows"]:
                key = stage, w["origin"]
                if shared.setdefault(key, w["market"]) != w["market"]:
                    raise ValueError("different market on same origin")
        proxy[name] = panel
        d = panel["initial"]["diagnostics"]
        gates[name] = {
            **checks(panel),
            "outside_years": d["outside_years"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
        }
    return {
        **meta,
        "kind": "resale_range_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
