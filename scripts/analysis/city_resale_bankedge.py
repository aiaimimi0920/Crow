"""Compare fresh and preceding bank sessions at adjacent decisions, not rolling snapshots."""

from bisect import bisect_left, bisect_right
from datetime import date
from itertools import combinations, islice
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_citybank import quotes
from .city_resale_citybank_source import LARGE
from .city_resale_edgeecho import match, targets
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

DISCOVERY = {"2022-05", "2022-11"}


def between(days, prices, early, late):
    if early >= late or late > days[-1]:
        raise ValueError("invalid signing interval")
    end = bisect_left(days, late)
    start = bisect_right(days, early)
    prior = bisect_left(days, early)
    n = end - start
    if n <= 0 or prior < n:
        return None
    old, new = days[prior - n : prior], days[start:end]
    required = set(old + new)
    ids = {
        k
        for k, q in prices.items()
        if next(islice(q, 20, 21), old[0]) < old[0] and q.keys() >= required
    }
    cities = ids - LARGE.keys()
    if not LARGE.keys() <= ids or len(cities) < 3:
        return None

    def tally(k, pool, dates):
        def vote(d):
            own = prices[k][d]
            mid = median(prices[j][d] for j in pool)
            return int(own > mid) - int(own < mid)

        return sum(map(vote, dates))

    votes = {
        k: [
            [tally(k, pool, dates) for pool in (LARGE, cities - {k})]
            for dates in (old, new)
        ]
        for k in sorted(cities)
    }
    return {
        "early": early,
        "late": late,
        "n": n,
        "old": [old[0], old[-1]],
        "new": [new[0], new[-1]],
        "votes": votes,
    }


def actions(h, tick, parts):
    if not h or h * (tick - 1000) >= 0:
        return ""

    def consensus(pair):
        return 1 if min(pair) > 0 else -1 if max(pair) < 0 else 0

    a, b = map(consensus, parts)
    flags = (a == h and b == -h, b == -h, a == -h, a == -h and b == h)
    return "".join(x for x, yes in zip("PBCD", flags, strict=True) if yes)


def replay(panel, cal, stage, data):
    initial = stage == "initial"
    prices = quotes(data)
    other = panel["revision" if initial else "initial"]["windows"]
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        m = history(cal, w, 2 if initial else 1)[-1]
        q = None
        stable = {}
        rows = {}
        if not initial or i:
            prev = other[i - int(initial)]
            if initial:
                match(w, prev)
            elif prev["origin"] != w["origin"]:
                raise ValueError("unmatched first call")
            q = between(data["days"], prices, prev["issued_on"], w["issued_on"])
            for k, parts in q["votes"].items() if q else ():
                if k not in prev["cities"] or k not in w["cities"]:
                    continue
                h = w["cities"][k]["forecast_sign"]["A"]
                if not h or h != prev["cities"][k]["forecast_sign"]["A"]:
                    continue
                stable[k] = h
                act = actions(h, cal[m][1][k], parts)
                if act:
                    rows[k] = {"actions": act, "month": w["reference_month"]}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "quotes": q,
                "stable": stable,
            }
        )
    return tape


def contrast(w, cal, exclude):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    if str(cal[t][0]) <= w["issued_on"]:
        raise ValueError("exit already observed")
    values = {}
    for k in w["stable"]:
        if k == exclude:
            continue
        ticks = [cal[add_months(t, j)][1][k] for j in range(7)]
        before, _, after = targets(ticks)
        r = w["cities"][k]
        if after != r["observed_sign"]:
            raise ValueError("target mismatch")
        x, y = [(v - 1000) / 10 for v in (ticks[0], ticks[-1])]
        values[k] = np.array([x, y, y - x, r["observed_pct"], after, after - before])
    pairs = []
    for k, j in combinations(values, 2):
        if w["stable"][k] != w["stable"][j]:
            continue
        v = w["quotes"]["votes"]
        old, new = [v[k][i][1] - v[j][i][1] for i in range(2)]
        if old * new < 0:
            pairs.append(values[k] - values[j] if new > 0 else values[j] - values[k])
    return {"n": len(pairs), "mean": np.mean(pairs, axis=0).tolist() if pairs else None}


def aggregate(by):
    n = len(by)
    active = np.array([v["n"] > 0 for v in by.values()])
    out = {
        "contrasts": by,
        "pairs": sum(v["n"] for v in by.values()),
        "months": int(active.sum()),
    }
    if not active.any():
        return dict(out, empty=4000, mean=None, ci=None)
    matrix = np.array([v["mean"] or [0] * 6 for v in by.values()])
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    samples = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    counts = active[samples].sum(axis=1)
    keep = counts > 0
    draws = matrix[samples[keep]].sum(axis=1) / counts[keep, None]
    return dict(
        out,
        empty=int((~keep).sum()),
        mean=matrix[active].mean(axis=0).tolist(),
        ci=np.quantile(draws, [0.025, 0.975], axis=0).tolist() if keep.any() else None,
    )


def mechanism(tape, cal):
    full = {w["origin"]: contrast(w, cal, None) for w in tape}
    clean = {
        w["origin"]: full[w["origin"]]
        if w["reference_month"] not in DISCOVERY
        else {"n": 0, "mean": None}
        for w in tape
    }
    return {
        "all": aggregate(full),
        "late": aggregate({k: v for k, v in full.items() if k >= "2022-01"}),
        "others": aggregate({w["origin"]: contrast(w, cal, "北京") for w in tape}),
        "excluded": aggregate(clean),
    }
