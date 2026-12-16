"""Pullback after local strength in a weak market, with a disjoint donor check."""

from collections import Counter
from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

DISCOVERY = ("2022-06", "2022-07", "2022-12", "2026-04")


def outside(t):
    origin = date.fromisoformat(t).replace(day=1)
    return all(
        not add_months(origin, -5)
        <= date.fromisoformat(v + "-01")
        <= add_months(origin, 5)
        for v in DISCOVERY
    )


def bound(ticks, shift):
    return prod(2 * x + shift for x in ticks) - 2000 ** len(ticks)


def decide(ticks, falling, n):
    if len(ticks) != 4:
        raise ValueError("need a quarter and one more month")
    prior = ticks[:3]
    streak = all(x > 1000 for x in prior)
    retained = bound(ticks, -1) > 0
    dip = ticks[-1] < 1000
    weak = 2 * falling > n
    flags = (
        streak and dip and weak,
        streak and dip,
        bound(prior, -1) > 0 and dip and weak,
        streak and not dip and weak,
    )
    return {
        "actions": "".join(
            a for a, f in zip("PBCD", flags, strict=True) if retained and f
        ),
        "streak": streak,
        "retained": retained,
        "dip": dip,
        "falling": falling,
    }


def plans(calls, prices, donors):
    weak = {k: bound(prices[k][:3], 1) < 0 for k in donors}
    rows, control = {}, {}
    for k, f in sorted(calls.items()):
        if direction(f) != -1:
            continue
        peers = donors - {k}
        if direction(median(calls[j] for j in peers)) != -1:
            continue
        dst = control if k in donors else rows
        dst[k] = decide(prices[k], sum(weak[j] for j in peers), len(peers))
    return rows, control


def replay(g, cal, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    keys = set(g["groups"]["joint"] + g["groups"]["market16"])
    if (
        len(keys) != 68
        or len(donors) != 35
        or not donors < keys
        or donors.intersection(g["groups"]["primary"])
    ):
        raise ValueError("unexpected panel")
    tape = []
    for w in g["windows"]:
        recent = history(cal, w, lag)
        dates = [add_months(recent[0], -1), *recent]
        rows, control = {}, {}
        if w["origin"] >= "2013-05" and all(
            d in cal and keys <= cal[d][1].keys() for d in dates
        ):
            if (
                w["cities"].keys() != keys
                or max(str(cal[d][0]) for d in dates) > w["issued_on"]
            ):
                raise ValueError("unavailable quarter")
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            prices = {k: [cal[d][1][k] for d in dates] for k in keys}
            rows, control = plans(calls, prices, donors)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "control": control,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, donors


def path(ticks):
    if len(ticks) != 6:
        raise ValueError("need six target months")

    def side(q):
        v = bound(q, 0)
        return (v > 0) - (v < 0)

    return {
        "halves": [side(ticks[:3]), side(ticks[3:])],
        "robust": bound(ticks, -1) > 0,
        "drop_one": all(bound(ticks[:i] + ticks[i + 1 :], -1) > 0 for i in range(6)),
    }


def audit(tape, keys, cal, control=False):
    totals = {
        part: {a: Counter(n=0, saved=0, lost=0, net=0, adverse=0) for a in "PBCD"}
        for part in ("all", "late", "outside", "clean")
    }
    errors = {(p, a): [] for p in totals for a in "PBCD"}
    paths = {}
    support = Counter()
    for w in tape:
        t = w["origin"]
        start = date.fromisoformat(t).replace(day=1)
        late = t >= "2022-01"
        fresh = outside(t)
        for k, r in w["control" if control else "rows"].items():
            if k not in keys:
                continue
            c = w["cities"][k]
            f = c["forecast_pct"]["A"]
            y = c["observed_pct"]
            gain = c["observed_sign"]
            ticks = [cal[add_months(start, i)][1][k] for i in range(1, 7)]
            if abs((prod(ticks) - 10**18) / 10**16 - y) > 1e-10:
                raise ValueError("different settlement")
            if late:
                support.update(n=1, up=int(gain > 0))
                if gain > 0:
                    paths.setdefault(t, {})[k] = path(ticks)
            for part, use in (
                ("all", True),
                ("late", late),
                ("outside", fresh),
                ("clean", fresh and k != "北京"),
            ):
                if not use:
                    continue
                for a in r["actions"]:
                    totals[part][a].update(
                        n=1,
                        saved=int(gain > 0),
                        lost=int(gain < 0),
                        net=gain,
                        adverse=adverse(ticks, -1),
                    )
                    errors[part, a].append(abs(y + f / 2) - abs(y - f))
    for (p, a), v in errors.items():
        totals[p][a]["delta"] = fsum(v)
    return {"parts": totals, "paths": paths, "support": support}
