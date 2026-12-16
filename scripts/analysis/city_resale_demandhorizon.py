"""Separate current demand from its lead over later resale price releases."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import combinations
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_demandclock as previous
from . import city_resale_dualorigin as union
from . import city_resale_signeddepth as depth
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_monthly import select

ARMS = depth.ARMS
PAIRS = depth.PAIRS
HORIZONS = {
    "sync": (-2, 1),
    "revision": (-1, 1),
    "current": (0, 1),
    "first": (3, 3),
    "second": (6, 3),
    "full": (6, 6),
}


def panel(pair, panels, t):
    m = add_months(date.fromisoformat(t).replace(day=1), -2)
    return {
        k: (*v["new"], prices(pair[1], m, k, 1, t)[0], prices(pair[0], m, k, 1, t)[0])
        for k, v in select(panels, t, t, 2).items()
        if k in pair[0][m]["ticks"]
    }


def votes(a, b):
    s = [int(x - y > 1) - int(y - x > 1) for x, y in zip(a, b, strict=True)]
    return (s[0] if s[0] == s[1] else 0, s[2], s[3])


def flags(group, k):
    a = group[k]
    n = len(group) - 1
    wins = [votes(a, b) for u, b in group.items() if u != k]

    def high(i):
        return n >= 2 and 3 * sum(v[i] > 0 for v in wins) >= 2 * n

    up = min(a[:2]) > 0 and high(0)
    return {
        "B": up and a[2] > 1000,
        "C": up,
        "Y": high(1) and a[2] > 1000,
        "P": up and a[3] > 1000,
        "H": up and min(a[2:]) > 1000,
        "R": up and a[2] < 1000,
    }


def replay(windows, clock, book, ids, train):
    data, (base, panels) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        obs = panel(base[0], panels, t)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            v = None
            if k in obs:
                v = {"current": "available", "changed": False}
                if a < 0:
                    p.update({arm: -a / 2 for arm, on in flags(obs, k).items() if on})
            cells[k] = {
                **project(c, p),
                "activity": v,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = depth.audit(rows)
    out.pop("outside")
    out["outside_pair"] = depth.effect(
        [q for t, k, q in out["actions"]["events"] if k not in ("北京", "深圳")]
    )
    return out


def extra_checks(stats, transfer, checks):
    return previous.extra_checks(stats, transfer, checks)


def tally(obs, values, base, sync):
    out = defaultdict(list)
    for k, j in combinations(obs, 2):
        v, n, u = votes(obs[k], obs[j])
        y = int(values[k] > values[j]) - int(values[k] < values[j])
        if not v or not y:
            continue
        out["all"].append(v * y)
        if (values[k] - base) * (values[j] - base) < 0:
            out["opposite"].append(v * y)
        if sync:
            continue
        if u * v < 0:
            out["contrary"].append(v * y)
        if n and u:
            for tag, key in (("volume", v), ("new", n), ("used", u)):
                out[tag].append(key * y)
            if not {k, j} & {"北京", "深圳"}:
                out["outside"].append(v * y)
    return out


def summarize(rows):
    rates = [Fraction(sum(seq), len(seq)) for seq in rows]
    return {
        "months": len(rows),
        "pairs": sum(map(len, rows)),
        "mean": str(sum(rates) / len(rates)),
        "drop": str((sum(rates) - max(rates)) / (len(rates) - 1))
        if len(rates) > 1
        else None,
    }


def diagnostics(pair, panels, schedule):
    # This function is called only after every forecast and paired comparison is complete.
    groups = defaultdict(lambda: defaultdict(list))
    for w in schedule:
        t = w["origin"]
        obs = panel(pair, panels, t)
        if not obs:
            continue
        origin = date.fromisoformat(t).replace(day=1)
        if not t < pair[0][add_months(origin, -1)]["public_by_day"]:
            raise ValueError("unexpected price visibility")
        for tag, (offset, length) in HORIZONS.items():
            end = add_months(origin, offset)
            values = {k: prod(prices(pair[0], end, k, length)) for k in obs}
            for key, seq in tally(obs, values, 1000**length, tag == "sync").items():
                groups[tag][key].append(seq)
    return {
        tag: {k: summarize(rows) for k, rows in g.items()} for tag, g in groups.items()
    }


def qualifies(report):
    full = report.get("full", {})
    if not all(k in full for k in ("volume", "used", "new", "outside", "opposite")):
        return False
    v = {k: Fraction(q["mean"]) for k, q in full.items()}
    return (
        v["volume"] > max(0, v["new"], v["used"])
        and min(v["outside"], v["opposite"]) > 0
    )
