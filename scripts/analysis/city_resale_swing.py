"""Identify successive price swings using only published monthly changes."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDHVRLM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def turns(xs):
    ends = []
    side = 0
    for i, x in enumerate(xs):
        if x == 1000:
            continue
        move = 1 if x > 1000 else -1
        if side == -move:
            ends.append(i)
        side = move
    return side, ends


def structure(xs, s):
    if not s or not xs:
        return None
    move, pivots = turns(xs)
    if move != s or len(pivots) < 2:
        return None

    def compare(i, j, *, bound=False):
        values = xs[i:j]
        ratio = prod(2 * x + (s if bound else 0) for x in values) - 2000 ** len(values)
        return direction(s * ratio)

    leg = pivots[-1]
    near = pivots[-2]
    gap = compare(near, len(xs))
    h = len(pivots) >= 4 and compare(pivots[-4], near) < 0
    v = len(pivots) >= 3 and compare(pivots[-3], leg) < 0
    b = h and v and gap < 0
    return {
        "age": len(xs) - leg,
        "gap": gap,
        "trend": h and v,
        "flags": {
            "B": b,
            "D": gap < 0,
            "H": h and gap < 0,
            "V": v and gap < 0,
            "R": b
            and all(
                compare(i, j, bound=True) < 0
                for i, j in [(near, len(xs)), (pivots[-4], near), (pivots[-3], leg)]
            ),
        },
    }


def replay(windows, clock, book, ids, train):
    own, market = book
    out = []
    seen = set()
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        count = min(25, 1 + (m.year - min(own).year) * 12 + m.month - min(own).month)
        cells = {}
        peers = None
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = direction(n)
            ticks = prices(own, m, k, count, at) if count >= 24 else []
            current = structure(ticks[-24:], s)
            prev = structure(ticks[:-1], s) if count == 25 else None
            p = dict.fromkeys(ARMS, n)
            if prev and prev["flags"]["B"]:
                p["L"] = -n / 2
            tag = None
            if current:
                for a, flag in current["flags"].items():
                    if flag:
                        p[a] = -n / 2
                if current["flags"]["B"]:
                    if peers is None:
                        peers = [
                            prod(prices(market, m, j, 6, at)) - 10**18
                            for j in market[m]["ticks"]
                        ]
                    if 2 * sum(s * q < 0 for q in peers) > len(peers):
                        p["M"] = -n / 2
                    event = (k, add_months(m, 1 - current["age"]))
                    tag = "repeat" if event in seen else "first"
                    seen.add(event)
            cells[k] = {**project(c, p), "shape": current, "tag": tag}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    years = defaultdict(list)
    cities = defaultdict(list)
    changes = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            r = c.get("shape")
            if not r:
                continue
            if r["trend"]:
                by[{-1: "short", 0: "equal", 1: "crossed"}[r["gap"]]].append(c)
            if c["tag"]:
                years[t[:4]].append(c)
                cities[k].append(c)
                by[c["tag"]].append(c)
                changes.append(
                    [
                        t,
                        k,
                        r["age"],
                        c["forecast_sign"]["N"],
                        c["observed_sign"],
                        c["tag"],
                    ]
                )

    def grouped(data):
        return {k: paired(cs, "B", "N") for k, cs in data.items()}

    return {
        "by_year": grouped(years),
        "by_city": grouped(cities),
        "first": paired(by["first"], "B", "N"),
        "structure": {
            k: {
                "n": len(by[k]),
                "hits": sum(
                    c["forecast_sign"]["N"] == c["observed_sign"] for c in by[k]
                ),
            }
            for k in ("short", "crossed", "equal")
        },
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "HVRLM":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["first"] = g["audit"]["first"]["net"] > 0
    for k in ("by_year", "by_city"):
        checks["without_" + k] = g["pairs"]["B-N"]["net"] > max(
            (v["net"] for v in g["audit"][k].values()), default=0
        )
    return {}
