"""New market disagreement and an exact diagnostic frontier for blending weights."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .city_rolling import EPSILON_PP

GROUPS = ("primary", "other48", "market16")


def decide(f, center, past):
    h = direction(f)
    if not h or direction(center) != -h or len(past) != 6:
        raise ValueError("invalid disagreement")
    home, market = past[-1]
    prior = {
        (h, h): "market",
        (-h, -h): "local",
        (h, -h): "ongoing",
        (-h, h): "swapped",
    }.get((home, market), "flat")
    valid = all(x * y for x, y in past)
    count = past.count((h, h))
    fresh = valid and prior == "market"
    flags = (fresh and count >= 4, fresh, valid and prior == "local", True)
    flip = direction((f + center) / 2) == -h
    return {
        "prior": prior,
        "count": count,
        "valid": valid,
        "actions": "".join(
            a for a, ok in zip("PBCD", flags, strict=True) if ok and flip
        ),
    }


def replay(g, cal, lag, parent):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    eligible = sorted(set(g["groups"]["joint"] + g["groups"]["market16"]) - set(donors))
    archive = {}
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        t = w["origin"]
        rows = {}
        center = None
        if t >= "2013-05":
            now = date.fromisoformat(t).replace(day=1)
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            center = median(calls[k] for k in donors)
            if add_months(m, -37) >= date(2013, 5, 1):
                old, keys = parent["corrections"][t]
                if old != center or set(keys) != {
                    k for k in eligible if direction(calls[k])
                }:
                    raise ValueError("different shrinkage inputs")
                for k in sorted(keys):
                    f = calls[k]
                    if direction(f) * direction(center) == -1:
                        past = [archive[add_months(now, j)][k] for j in range(-6, 0)]
                        rows[k] = decide(f, center, past)
            archive[now] = {
                k: (direction(calls[k]), direction(center)) for k in eligible
            }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "center": center,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def threshold(a, m):
    if direction(a) * direction(m) != -1:
        raise ValueError("not opposite")
    x = Fraction(abs(a))
    return (x + Fraction(EPSILON_PP)) / (x + Fraction(abs(m)))


def diagnostics(g, tape, offset):
    keys = {k: i for i, name in enumerate(GROUPS) for k in g["groups"][name]}
    flows = [{"all": {}, "late": {}} for _ in GROUPS]
    events = []
    for w in tape:
        t = w["origin"]
        active = {k for k, r in w["rows"].items() if "D" in r["actions"]}
        sides = {k: w["cities"][k]["forecast_sign"]["A"] for k in active}
        for k, r in w["rows"].items():
            c = w["cities"][k]
            f = c["forecast_pct"]["A"]
            h = direction(f)
            gain = -h * c["observed_sign"]
            cut = threshold(f, w["center"])
            if (cut < Fraction(1, 2)) != (k in active):
                raise ValueError("rounding at midpoint")
            j = keys[k]
            events.append((cut, h, offset + j, t, gain))
            if k not in active:
                continue
            common = len({keys[i] for i, v in sides.items() if v == h}) == 3
            for part in ("all", "late") if t >= "2022-01" else ("all",):
                name = str(h) + ":" + r["prior"]
                counts = flows[j][part].setdefault(name, Counter())
                counts.update(
                    n=1, net=gain, common=int(common), common_net=gain * int(common)
                )
    return flows, events


def paths(events, side):
    changes = defaultdict(lambda: np.zeros((3, 6), dtype=np.int32))
    for cut, h, j, t, gain in events:
        if side and side != h:
            continue
        changes[cut][0, j] += gain
        if t >= "2020-07":
            changes[cut][1, j] += gain
        if t >= "2022-01":
            changes[cut][2, j] += gain
    steps = [np.zeros((3, 6), dtype=np.int32)] + [changes[q] for q in sorted(changes)]
    return np.cumsum(steps, axis=0)


def frontier(events):
    both = paths(events, 0)
    up, down = paths(events, 1), paths(events, -1)

    def report(left, right):
        maximum = np.zeros((3, 6), dtype=int)
        best = n = 0
        for row in left:
            x = right + row
            maximum = np.maximum(maximum, x.max(axis=0))
            floor = x[:, 0].min(axis=1)
            best = max(best, int(floor.max()))
            n += int(((floor > 0) & (x[:, 1:].min(axis=(1, 2)) >= 0)).sum())
        return {
            "paths": len(left) * len(right),
            "best": best,
            "positive": n,
            "maximum": maximum.tolist(),
        }

    return {"common": report(both[:1], both), "split": report(up, down)}
