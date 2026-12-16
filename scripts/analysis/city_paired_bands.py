"""Pair two consecutive size releases without filling missing prices or shifting bands."""

from __future__ import annotations

import json
from datetime import date
from itertools import permutations
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT
from src.analysis.six_month.contracts import add_months

from .city_breadth_source import BANDS
from .city_direction import direction
from .city_newhome_dual_source import PANEL
from .city_transfer_tables import EN_MONTHS
from .run_city_early_cross import cold
from .run_city_regime import _verified
from .run_city_revision_newhome import DUAL
from .run_city_transfer_source import MONTHS, release

RESALE = (
    "nbs-size-early-20261212-v1.json",
    "nbs-size-201301-201306-v1.json",
    "nbs-size-201912-202610-v1.json",
    "city-size-fill-source-20261212-v1.json",
    "city-transfer-source-20261213-v1.json",
    "city-barometer-source-20261213-v1.json",
    "city-timing-source-20261213-v2.json",
    "city-resistance-source-20261213-v1.json",
)
ORDERS = ["".join(p) for p in permutations("012")]


def calendar(inputs: dict, source: dict) -> dict:
    def rows(name: str) -> list:
        return json.loads(_verified(OUTPUT_ROOT / name, inputs[name]))["sources"]

    dual = rows(DUAL.name)
    if (
        source["bands"] != list(BANDS)
        or source["basis"] != "previous_month_1000"
        or tuple(r["observation_month"] for r in source["sources"])
        != tuple(m for m in MONTHS if m not in EN_MONTHS)
    ):
        raise ValueError("unexpected new-build size basis or calendar")
    cal = {}
    for m, r in zip(MONTHS, dual, strict=True):
        if m != r["observation_month"] or r["ticks"].keys() != set(PANEL):
            raise ValueError("wrong aggregate series")
        cal[m] = {
            "public": r["public_by_day"],
            "overall": {k: x[0] for k, x in r["ticks"].items()},
            "old": {},
            "new": {},
        }
    for r in source["sources"]:
        entry = cal[r["observation_month"]]
        if entry["public"] != r["public_by_day"] or r["ticks"].keys() != set(PANEL):
            raise ValueError("inconsistent new-build release")
        entry["new"] = r["ticks"]
    for name in RESALE:
        for r in rows(name):
            m = r["observation_month"]
            entry = cal[m]
            if entry["public"] != release(r):
                raise ValueError("inconsistent resale release")
            for k in r["bands"][BANDS[0]]:
                if k in entry["old"]:
                    raise ValueError("duplicate resale row")
                values = [r["bands"][b][k] for b in BANDS]
                if k == "大理" and m == "2017-02":
                    values[0] = None
                entry["old"][k] = [None if v is None else round(v * 10) for v in values]
    if any(entry["old"].keys() != set(PANEL) for entry in cal.values()):
        raise ValueError("incomplete resale calendar")
    return cal


def flags(old: list, new: list, city: list, home: list) -> dict:
    if any(len(x) != 3 for x in (*old, *new)) or any(
        len(x) != 2 for x in (old, new, city, home)
    ):
        raise ValueError("need two months and three bands")

    def rises(a: int, b: int) -> int:
        return b - a if b > 1000 else 0

    up = [rises(a, b) for a, b in zip(*new, strict=True)]
    better = [b - a for a, b in zip(*old, strict=True)]
    both = [min(x, y) for x, y in zip(up, better, strict=True)]
    votes = {
        p: sum(up[int(i)] > 0 and v > 0 for i, v in zip(p, better, strict=True)) >= 2
        for p in ORDERS
    }
    return {
        **votes,
        "B": votes["012"],
        "M": rises(*home) > 0 and city[1] > city[0],
        "A": sorted(up)[1] > 0 and sorted(better)[1] > 0,
        "W": votes["012"] and all(v != 1 for v in both),
    }


def decide(
    n: float, ticks: list[int], others: int, old: list, new: list, home: list
) -> dict:
    if len(ticks) != 3 or not 0 <= others <= 51:
        raise ValueError("wrong observation set")
    local = cold(ticks)
    eligible = n < 0 and local < 0 and others >= 26
    valid = all(row and None not in row for row in (*old, *new))
    actions = flags(old, new, ticks[-2:], home) if eligible and valid else {}
    pct = {q: -n / 2 if actions.get(q) else n for q in (*ORDERS, *"BMAW")}
    pct.update(N=n, I=local, H=n / 2 if actions.get("B") else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": bool(actions.get("B")),
        "roll": bool(actions.get("M")),
        "eligible": eligible,
        "complete": valid,
        "others": others,
    }


def forecast(w: dict, cal: dict, stage: str) -> dict:
    t = date.fromisoformat(w["origin"])
    init = stage == "initial"
    if (
        stage not in ("initial", "revision")
        or t.day != 12
        or w["cities"].keys() != set(PANEL)
    ):
        raise ValueError("invalid joint origin")
    m = add_months(t, -2 if init else -1)
    at = w["origin"] if init else w["issued_on"]
    pair = [cal[str(add_months(m, i))[:7]] for i in (-1, 0)]
    if (
        not (pair[0]["public"] < pair[1]["public"] <= at < w["label_ready"])
        or (not init and pair[1]["public"] != at)
        or (init and cal[str(add_months(m, 1))[:7]]["public"] <= at)
    ):
        raise ValueError("misaligned public day")
    quotes = {
        k: c["ticks"][:3] if init else c["ticks"][1:] for k, c in w["cities"].items()
    }
    falls = {k for k, v in quotes.items() if prod(v) < 10**9}
    result = {}
    for k, c in w["cities"].items():
        old = [row["old"][k] for row in pair]
        new = [row["new"].get(k) for row in pair]
        home = [row["overall"][k] for row in pair]
        call = decide(
            c["forecast_pct"]["I" if init else "N"],
            quotes[k],
            len(falls - {k}),
            old,
            new,
            home,
        )
        if (
            call["flip"]
            or call["roll"]
            or call["forecast_pct"]["A"] != call["forecast_pct"]["N"]
        ):
            call["evidence"] = {
                "old": old,
                "new": new,
                "home": home,
                "ticks": quotes[k],
            }
        result[k] = call
    return result
