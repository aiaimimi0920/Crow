"""Test whether the apparent annual lead is concentrated in the older half."""

from collections import Counter
from fractions import Fraction
from math import prod

import numpy as np

from .city_pmi_once import prices
from .city_resale_flatfill import history
from .city_resale_rallyguard import strength
from .city_resale_yearmean import update


def ratios(resale, new, half):
    if len(resale) != 12 or len(new) != 12:
        raise ValueError("expected two full half-years")

    def side(ticks, s):
        return prod(2 * x - s for x in ticks[:6]), prod(2 * x + s for x in ticks[6:])

    early, recent = side(resale, half)
    a, b = side(new, -half)
    return Fraction(early, recent), Fraction(early * b, recent * a), recent < b


def signal(resale, new):
    r, g, below = ratios(resale, new, 1)
    x, y, _ = ratios(resale, new, 0)
    p = min(r, g) > 1
    flags = p, r > 1, g > 1, min(x, y) > 1, p and below
    return "".join(a for a, on in zip("PABCD", flags, strict=True) if on), (r, g)


def decide(c, flags, b):
    result = update(c, "")
    for a in flags:
        if b >= 0 or c["forecast_pct"]["J"] != -b / 2:
            raise ValueError("unexpected leader restoration")
        result["forecast_pct"][a] = b
        result["forecast_sign"][a] = -1
    result["flags"] = flags
    return result


def replay(g, ref, cal, pairs, lag):
    picked = {
        (e["origin"], e["city"])
        for key in ("joint", "market16")
        for e in ref[key]["ledger"]
        if "L" in e["flags"]
    }
    tape, events, controls = [], [], []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        t, at = w["origin"], w["issued_on"]
        cells = {k: decide(c, "", 0) for k, c in w["cities"].items()}
        for pair in pairs if i >= 19 else ():
            u, v = (p[m] for p in pair)
            if max(u["public_by_day"], v["public_by_day"]) > at:
                raise ValueError("future comparison")
            pts = {k: (q[1], q[1] - v["ticks"][k][1]) for k, q in u["ticks"].items()}
            for k in pts:
                c = w["cities"][k]
                leader = (t, k) in picked
                l = c["forecast_pct"]["L"]
                b = -2 * l if leader else l
                if b >= 0:
                    continue
                info = strength(pair, m, k, at, pts)
                if leader != (info["up"] and info["leader"]):
                    raise ValueError("unmatched historical leader")
                if not info["up"]:
                    continue
                flags, ratios_ = signal(*(prices(p, m, k, 12, at) for p in pair))
                y = c["observed_sign"]
                if not leader:
                    controls.append((t, k, "P" in flags, y))
                    continue
                picked.remove((t, k))
                if c["forecast_sign"]["J"] == 1:
                    cells[k] = decide(c, flags, b)
                    events.append((t, k, flags, ratios_, -y, str(m)[:7]))
        tape.append({**w, "cities": cells, "plans": {}})
    if picked:
        raise ValueError("missing original intervention")
    return tape, events, controls


def ceiling(rows):
    ranks = [
        {x: i for i, x in enumerate(sorted({v[3][j] for v in rows}, reverse=True), 1)}
        for j in (0, 1)
    ]
    grid = np.zeros([len(r) + 1 for r in ranks], dtype=int)
    for _, _, _, (x, y), gain, _ in rows:
        grid[ranks[0][x], ranks[1][y]] += gain
    z = grid.cumsum(0).cumsum(1)
    return {"both": int(z.max()), "R": int(z[:, -1].max()), "G": int(z[-1].max())}


def matched(rows):
    groups: dict[str, list] = {}
    yes: Counter[int] = Counter()
    no: Counter[int] = Counter()
    for t, _, p, y in rows:
        groups.setdefault(t, [[], []])[int(p)].append(y)
        (yes if p else no)[y] += 1
    common = [(a, b) for a, b in groups.values() if a and b]
    n = sum(len(b) for a, b in common)
    diff = sum(b.count(-1) - Fraction(len(b) * a.count(-1), len(a)) for a, b in common)
    return {
        "weaker": dict(yes),
        "other": dict(no),
        "months": len(common),
        "n_weaker_matched": n,
        "difference": float(diff / n) if n else None,
    }


def audit(tape, members, events, controls):
    rows = [r for r in events if r[1] in members]
    filtered = {}
    for name, skip in (
        ("all", set()),
        ("no_hk", {"海口"}),
        ("no_bs", {"北京", "深圳"}),
    ):
        part = [r for r in rows if r[1] not in skip]
        calls = [
            w["cities"][k]
            for w in tape
            for k in members
            if k not in skip and k in w["cities"] and "P" in w["cities"][k]["flags"]
        ]
        filtered[name] = {
            "ceiling": ceiling(part),
            "net": sum(-c["observed_sign"] for c in calls),
            "error_sum_change": sum(
                abs(c["forecast_pct"]["P"] - c["observed_pct"])
                - abs(c["forecast_pct"]["J"] - c["observed_pct"])
                for c in calls
            ),
        }
    return {
        "events": [[t, k, f, v, m] for t, k, f, _, v, m in rows],
        "subsets": filtered,
        "controls": matched([r for r in controls if r[1] in members]),
    }


def shared(results, key):
    events = [
        {(k, m) for _, k, f, _, m in z["audit"][key]["events"] if "P" in f}
        for z in results.values()
    ]
    return len(set.intersection(*events))
