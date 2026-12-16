"""Evaluate short rebounds during a sustained broad annual price decline."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import combinations
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BROAD_WINTER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9f99b41de3abcf495748d97776b45b17ffd3e5937c381a933e617e3afa90b480"
FULL = (1 << len(BASKET)) - 1


def annual(ref: Calendar, end: date, at: date) -> list[int]:
    start = add_months(end, -22)
    if start < date(2013, 1, 1):
        return []
    history = [add_months(start, i) for i in range(23)]
    if any(ref[m][0] > at for m in history):
        raise ValueError("unpublished evidence")
    masks = [0] * 12
    for bit, city in enumerate(BASKET):
        values = [round(ref[m][1][city] * 10) for m in history]
        for j in range(12):
            if prod(values[j : j + 12]) < 1000**12:
                masks[j] |= 1 << bit
    return masks


def broad(masks: list[int], mask: int = FULL, span: int = 12) -> bool:
    return len(masks) == 12 and all(
        2 * (v & mask).bit_count() > mask.bit_count() for v in masks[-span:]
    )


def decide(f: dict, masks: list[int]) -> dict:
    up = direction(f["B"]) > 0
    return forecast(
        f,
        (up and broad(masks), up and broad(masks, span=6), up and broad(masks, span=1)),
        breadth=[x.bit_count() for x in masks],
    )


def subset(ws: list[dict], cities: tuple[str, ...] = ()) -> dict:
    cells = [c for w in ws for k, c in w["cities"].items() if not cities or k in cities]
    return {
        "months": len(ws),
        "rises": sum(c["observed_sign"] > 0 for c in cells),
        "caught": {
            j: sum(c["observed_sign"] == 1 == c["forecast_sign"][j] for c in cells)
            for j in "XB"
        },
        **{j: paired(cells, j, "X") for j in "BMN"},
    }


def sensitivity(ws: list[dict], masks: dict[str, list[int]], mask: int) -> dict:
    selected = [w for w in ws if broad(masks[w["origin"]], mask)]
    pool = [
        c
        for w in selected
        for c in w["cities"].values()
        if c["forecast_sign"]["X"] > 0
        and c["forecast_pct"]["X"] == c["forecast_pct"]["D"] == c["forecast_pct"]["Z"]
    ]
    won = sum(c["observed_sign"] < 0 for c in pool)
    lost = sum(c["observed_sign"] > 0 for c in pool)
    return {
        "months": len(selected),
        "n": len(pool),
        "gained": won,
        "lost": lost,
        "net": won - lost,
    }


def summarize(ws: list[dict], masks: dict[str, list[int]]) -> dict:
    years = {
        y: subset([w for w in ws if w["origin"][:4] == y])
        for y in sorted({w["origin"][:4] for w in ws})
    }
    full = subset(ws)
    active = [w for w in ws if broad(masks[w["origin"]])]
    omit = {
        a + "/" + b: full["B"]["net"] - years[a]["B"]["net"] - years[b]["B"]["net"]
        for a, b in combinations(years, 2)
    }
    odd = sum(1 << j for j in range(0, len(BASKET), 2))

    def check(mask: int) -> dict:
        return sensitivity(ws, masks, mask)

    return {
        "years": years,
        "omit_two": omit,
        "all": full,
        "active": subset(active),
        "weak": subset(ws[-52:-4]),
        "recent": subset(ws[-70:]),
        "without_2023": subset([w for w in ws if not w["origin"].startswith("2023")]),
        "cities": {k: subset(ws, (k,)) for k in TRAIN_CITIES},
        "odd": check(odd),
        "even": check(FULL ^ odd),
        "leave_one": {k: check(FULL ^ (1 << i)) for i, k in enumerate(BASKET)},
    }


def build() -> dict:
    _, ref, *_ = load_inputs()
    history: dict[str, dict[str, list[int]]] = {"initial": {}, "revision": {}}

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t = w["origin"]
        stage = "initial" if t == w["issued_on"] else "revision"
        at = date.fromisoformat(w["issued_on"])
        m = add_months(
            date.fromisoformat(t).replace(day=1), -2 if stage == "initial" else -1
        )
        if str(m)[:7] != w["reference_month"] or w["issued_on"] < t:
            raise ValueError("inconsistent observation month")
        masks = annual(ref, m, at)
        if history[stage].setdefault(t, masks) != masks:
            raise ValueError("inconsistent reference panel")
        return {k: decide(c["forecast_pct"], masks) for k, c in w["cities"].items()}

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_broad_winter", rule, lambda _: {})
    for stage, g in doc["joint"].items():
        g["focus"] = summarize(join(doc["publication_proxy"], stage), history[stage])
    f = doc["joint"]["initial"]["focus"]
    checks = doc["checks"]
    checks["any_two"] = min(f["omit_two"].values()) > 0
    checks["halves"] = min(f["odd"]["net"], f["even"]["net"]) > 0
    return {
        **doc,
        "passed": all(checks.values()),
        "reference_cities": BASKET,
        "annual_declines": history,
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
