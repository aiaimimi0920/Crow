"""Separate strong turnover with ongoing price declines from actual price recoveries."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_monthly import select
from .city_reversal_metrics import paired

ARMS = "NBDPREFWM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def extreme(v):
    return v >= 1000 or v <= -500


def apply(n, ticks, monthly, weekly):
    if len(ticks) != 3:
        raise ValueError("incomplete quarter")
    s = direction(n)
    last = (ticks[-1] - 1000) * s < 0
    price = last and (prod(ticks) - 10**9) * s < 0
    v = monthly if monthly is not None else weekly
    same = v is not None and v * s > 0
    flags = {
        "B": price and same,
        "D": last and same,
        "P": price and v is not None,
        "R": price and v is not None and v * s < 0,
        "E": price and same and extreme(v),
        "F": price,
        "W": price and weekly is not None and weekly * s > 0,
        "M": price and monthly is not None and monthly * s > 0,
    }
    return {a: -n / 2 if flags.get(a) else n for a in ARMS}


def replay(windows, clock, book, ids, train):
    own, monthly, weekly = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cur = select(monthly, t, at, 2)
        src = "gj" if t[:7] >= "2022-01" else "boc"
        week = weekly.get(t[:7], {}).get(src, {})
        cells = {}
        for k, c in w["cities"].items():
            ticks = prices(own, m, k, 3, at)
            a = cur[k]["yoy"] * 10 if k in cur else None
            b = week[k][0] if k in week else None
            v = a if a is not None else b
            p = apply(c["forecast_pct"]["N"], ticks, a, b)
            cells[k] = {
                **project(c, p),
                "source": "monthly" if k in cur else src,
                "volume": v,
                "last": direction(ticks[-1] - 1000),
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    truth = Counter()
    changes = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            v = c.get("volume")
            if v is None:
                continue
            truth[c["observed_sign"]] += 1
            by[c["source"]].append(c)
            by[k].append(c)
            key = f"{direction(v)}/{c['last']}"
            by[key].append(c)
            if extreme(v):
                by["extreme/" + key].append(c)
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                changes.append([t, k, c["forecast_sign"]["N"], c["observed_sign"], v])

    def stats(cs):
        return {
            **paired(cs, "B", "N"),
            "up": sum(c["observed_sign"] > 0 for c in cs),
            "down": sum(c["observed_sign"] < 0 for c in cs),
            "base": sum(c["forecast_sign"]["N"] == c["observed_sign"] for c in cs),
        }

    return {
        "by": {k: stats(cs) for k, cs in by.items()},
        "truth": dict(truth),
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "PREFWM":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    by = g["audit"]["by"]
    for k in ("monthly", "boc", "gj"):
        checks[k] = k in by and by[k]["net"] > 0
    for city in ("北京", "深圳"):
        checks["omit_" + city] = g["pairs"]["B-N"]["net"] > by.get(city, {}).get(
            "net", 0
        )
    return {}
