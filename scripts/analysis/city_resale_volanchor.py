"""Distinguish movement in watch lists from repeatedly selecting the same cities."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_upmass as past
from .city_pmi_once import prices
from .city_resale_riderank import allocation

ARMS = past.ARMS
PAIRS = past.PAIRS
METHODS = ("moving", "fixed", "up", "fixed_up", "difference", "price", "random")
ANCHORS = ("2015-05", "2018-05", "2021-05", "2024-05")
BREAK = "2023-09"


def replay(windows, clock, book, ids, train):
    rows = past.replay(windows, clock, book, ids, train)
    cal = book[1][0][0]
    fixed = {}
    late = {}
    for w in rows:
        t = w["origin"]
        if t[:7] in (*ANCHORS, BREAK):
            info = clock[t]
            m = date.fromisoformat(info["reference_month"] + "-01")
            saved = {
                k: past.history(prices(cal, m, k, 27, info["issued_on"])) for k in ids
            }
            if t[:7] == BREAK:
                late = saved
            else:
                fixed = saved
        for k, c in w["cities"].items():
            if "stretch" in c:
                c["anchors"] = (fixed[k], late.get(k))
    return rows


def metrics(c, late):
    current = c["stretch"][1]
    anchor = c["anchors"][int(late)]
    return (
        current[3],
        anchor[3],
        current[0],
        anchor[0],
        current[3] - anchor[3],
        current[5],
        0,
    )


def split(x, y):
    both = min(x, y)
    return both, x - both, y - both


def study(rows, divisor, late):
    slots = miss = events = large = 0
    earnings = dict.fromkeys(METHODS, Fraction())
    first = earnings.copy()
    last = {}
    joint = [[Fraction() for _ in range(3)] for _ in range(3)]
    city = defaultdict(Fraction)
    times = []
    weights = []
    for i, w in enumerate(rows):
        cs = {k: c for k, c in w["cities"].items() if "stretch" in c}
        budget = len(cs) // divisor
        slots += budget
        values = {k: metrics(c, late) for k, c in cs.items()}
        ranks = {
            a: allocation({k: v[j] for k, v in values.items()}, budget)
            for j, a in enumerate(METHODS)
        }
        times.append(Fraction())
        weights.append(
            [
                w["origin"],
                {
                    k: [str(ranks[a][k]) for a in ("moving", "fixed")]
                    for k in sorted(cs)
                    if ranks["moving"][k] or ranks["fixed"][k]
                },
            ]
        )
        for k, c in cs.items():
            x, y = ranks["moving"][k], ranks["fixed"][k]
            win = c["observed_sign"] > 0
            big = c["observed_pct"] >= 1
            for z, amount in zip(joint, split(x, y), strict=True):
                z[0] += amount
                z[1] += amount * win
                z[2] += amount * big
            if not win:
                continue
            miss += 1
            large += int(big)
            start = k not in last or i - last[k] >= 6
            last[k] = i
            events += int(start)
            for a, r in ranks.items():
                earnings[a] += r[k]
                if start:
                    first[a] += r[k]
            city[k] += x - y
            times[-1] += x - y
    gain = sum(times)
    return {
        "places": slots,
        "misses": miss,
        "large": large,
        "events": events,
        "capture": {a: str(v) for a, v in earnings.items()},
        "first": {a: str(v) for a, v in first.items()},
        "overlap": [list(map(str, v)) for v in joint],
        "without_city": str(gain - max([0, *city.values()])),
        "without_half": str(
            gain - max([0, *[sum(times[i : i + 6]) for i in range(len(times) - 5)]])
        ),
        "weights": weights,
    }


def audit(rows):
    z = past.audit(rows)
    common = [w for w in rows if w["origin"] >= ANCHORS[0]]
    sets = {"all": common, "late": [w for w in common if w["origin"] >= BREAK]}
    for start, end in zip(ANCHORS, (*ANCHORS[1:], "2026-05"), strict=True):
        batch = [w for w in common if start <= w["origin"][:7] < end]
        if batch:
            sets[start] = batch
    result = {}
    for name, batch in sets.items():
        result[name] = {str(n): study(batch, n, name == "late") for n in (4, 16)}
        if name in ("all", "late"):
            expected = z["warnings"][name]
            report = result[name]["4"]
            if (
                report["places"] != expected["places"]
                or report["capture"]["moving"] != expected["earned"]["absolute"]
            ):
                raise ValueError("unmatched watch list")
    return {**z, "watch": result}


def extra_checks(stats, transfer, checks):
    past.extra_checks(stats, transfer, checks)
    for name, z in (
        ("joint", stats["joint"]),
        ("external", stats["external"]),
        ("other", transfer["market16"]),
    ):
        for period in ("all", "late"):
            for n in ("4", "16") if name == "joint" else ("4",):
                a = z["all"]["audit"]["watch"][period][n]
                c = a["capture"]
                checks[f"{name}_{period}_{n}_moving"] = (
                    all(
                        Fraction(c["moving"]) > Fraction(c[k])
                        for k in ("fixed", "price", "random")
                    )
                    and min(Fraction(a[k]) for k in ("without_half", "without_city"))
                    > 0
                    and Fraction(a["first"]["moving"]) > Fraction(a["first"]["fixed"])
                )
    return {}
