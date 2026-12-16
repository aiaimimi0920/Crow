"""Filter a fixed rebound alarm by deceleration among ex ante leaders."""

from collections import Counter
from datetime import date
from itertools import pairwise

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_resale_era import MAIN, PEERS
from .city_resale_flatfill import history
from .city_resale_peakslide import trajectory
from .city_resale_shockproof import floor_after_shocks
from .city_resale_yearspread import changes

ARMS = "PABCD"


def panel(cal, table, m, members, day):
    months = [add_months(m, j) for j in range(-5, 1)]
    if any(u not in cal or not set(members) <= cal[u][1].keys() for u in months):
        return {}
    prior, annual = table[months[2]]
    if max(prior, *(cal[u][0] for u in months)) > day:
        raise ValueError("future prices")
    result = {}
    for k in members:
        x = trajectory([cal[u][1][k] for u in months])
        leader = annual[k] > 1000 and x["start"][0] > 0
        result[k] = (leader, x["end"][2] < x["start"][0], x["B"])
    return result


def decide(panel, k):
    if not panel:
        return "A", None
    peers = [v for j, v in panel.items() if j != k]
    leaders = [v for v in peers if v[0]]
    fade = sum(v[1] for v in leaders)
    last = sum(v[2] for v in leaders)
    broad = sum(v[1] for v in peers)
    majority = 2 * len(leaders) > len(peers)
    brake = 2 * fade > len(leaders)
    flags = (
        majority and brake,
        True,
        majority and 2 * last > len(leaders),
        2 * broad > len(peers),
        brake,
    )
    return "".join(a for a, ok in zip(ARMS, flags, strict=True) if ok), {
        "others": len(peers),
        "leaders": len(leaders),
        "fade": fade,
        "last": last,
        "broad": broad,
    }


def cell(c, panel, k):
    values = c["forecast_pct"]
    f = {a: values[a] for a in "NLJ" if a in values}
    flags, proof = decide(panel, k) if changes(c, "D") else ("", None)
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS})
    signs = {a: direction(x) for a, x in f.items()}
    if f["A"] != values["D"] or any(bool(signs[a]) != bool(signs["J"]) for a in ARMS):
        raise ValueError("different rebound pool or coverage")
    return {
        "forecast_pct": f,
        "forecast_sign": signs,
        "brake": proof,
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
    }


def replay(g, cal, table, lag):
    def convert(w, points):
        return {
            **w,
            "cities": {k: cell(c, points[k], k) for k, c in w["cities"].items()},
        }

    tape = []
    early = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        pools = (
            (MAIN, PEERS) if i < 19 else (g["groups"]["joint"], g["groups"]["market16"])
        )
        points = {}
        for members in pools:
            data = panel(cal, table, m, members, date.fromisoformat(w["issued_on"]))
            points.update(dict.fromkeys(members, data))
        tape.append(convert(w, points))
        if i < 19:
            v = g["early_windows"][i]
            if any(w[k] != v[k] for k in ("origin", "reference_month", "issued_on")):
                raise ValueError("early clock mismatch")
            early.append(convert(v, points))
    return tape, early


def ceilings(seq, members, arm="A"):
    """Deliberately optimistic hindsight bounds, not replayed predictions."""
    keys = sorted(members)
    if any(
        str(add_months(date.fromisoformat(u["origin"]), 1)) != v["origin"]
        for u, v in pairwise(seq)
    ):
        raise ValueError("missing origin")
    raw = np.array(
        [
            [
                int(hit(w["cities"][k], arm)) - int(hit(w["cities"][k], "J"))
                for k in keys
            ]
            for w in seq
        ]
    )
    result = {}
    for name, gain in (("month", raw), ("city", np.maximum(raw, 0))):
        total = gain.sum(1, keepdims=True)
        choices = np.maximum(np.column_stack((total, total - gain)), 0)
        years: Counter[str] = Counter()
        for w, value in zip(seq, choices[:, 0], strict=True):
            years[w["origin"][:4]] += int(value)
        floors = floor_after_shocks(choices)
        result[name] = {
            "total": sum(years.values()),
            "by_year": dict(years),
            "drop_two_years": sum(sorted(years.values())[:-2]),
            "two_months": int(floors[0]),
            "also_one_city": int(min(floors[1:])),
            "omitted": keys[int(floors[1:].argmin())],
        }
    return {"ceilings": result}
