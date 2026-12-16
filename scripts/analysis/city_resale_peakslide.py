"""Within-city price cooling and two hindsight-only limits on a fixed pool."""

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import bounds, history
from .city_resale_shockproof import floor_after_shocks

ARMS = "PABCEWFD"


def trajectory(ticks):
    if len(ticks) != 6:
        raise ValueError("need consecutive quarters")
    early, late = bounds(ticks[:3]), bounds(ticks[3:])
    top = early[0] > 0
    fade = late[2] < early[0]
    last = (2 * ticks[-1] + 1) ** 3 - 2000**3 < early[0]
    return {
        "start": early,
        "end": late,
        "last": ticks[-1],
        "P": top and fade and last,
        "A": top and fade,
        "B": top and last,
        "E": early[1] > 0 and max(late[1], (2 * ticks[-1]) ** 3 - 2000**3) < early[1],
    }


def decide(data, main, k):
    pool = [data[j] for j in main if j != k]
    if not pool:
        raise ValueError("no price peers")
    local = data[k]
    p = local["P"]
    leader = sum(x["start"][2] < local["start"][0] for x in pool)
    broad = sum(x["P"] for x in pool)
    flags = {a: local[a] for a in "PABE"}
    flags.update(
        C=p and local["last"] <= 1000,
        W=p and 2 * leader > len(pool),
        F=p and 2 * broad > len(pool),
        D=True,
    )
    return "".join(a for a in ARMS if flags[a]), {
        **local,
        "leader": leader,
        "broad": broad,
        "n": len(pool),
    }


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        pool = {
            k
            for k, c in w["cities"].items()
            if c["forecast_sign"]["D"] != c["forecast_sign"]["J"]
        }
        data = {}
        if pool:
            months = [add_months(m, j) for j in range(-5, 1)]
            if i < 19 or any(str(cal[q][0]) > w["issued_on"] for q in months):
                raise ValueError("unavailable price")
            for k in set(g["groups"]["joint"]) | pool:
                data[k] = trajectory([cal[q][1][k] for q in months])
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            flags, proof = (
                decide(data, g["groups"]["joint"], k) if k in pool else ("", None)
            )
            f.update({a: -f["L"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if (
                f["D"] != r["forecast_pct"]["D"]
                or len(set(map(bool, signs.values()))) != 1
            ):
                raise ValueError("changed pool or coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "evidence": proof,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append({**w, "cities": cells})
    return tape


def ceiling(seq, a):
    """Allow a new oracle timing choice even after each city omission."""
    keys = sorted(seq[0]["cities"])
    monthly = []
    best = 0
    expected = 0.0
    for w in seq:
        benefit = []
        all_options = []
        n = 0
        for k in keys:
            c = w["cities"][k]
            s = c["forecast_sign"]
            action = s[a] != s["J"]
            if s["D"] != s["J"]:
                all_options.append(-c["observed_sign"])
            elif action:
                raise ValueError("action outside pool")
            n += int(action)
            benefit.append(-c["observed_sign"] if action else 0)
        if n:
            best += sum(sorted(all_options, reverse=True)[:n])
            expected += n * sum(all_options) / len(all_options)
        total = sum(benefit)
        monthly.append([total, *(total - x for x in benefit)])
    optional = np.maximum(0, np.array(monthly))
    floors = floor_after_shocks(optional)
    return {
        "best_cities": best,
        "expected": expected,
        "best_timing": int(optional[:, 0].sum()),
        "timing_two_months": int(floors[0]),
        "timing_also_one_city": int(min(floors[1:])),
        "omitted": keys[int(floors[1:].argmin())],
    }
