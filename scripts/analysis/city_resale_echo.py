"""Short-lived calendar excursions in previously released resale price tables."""

from collections import Counter, defaultdict
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_drift import moves
from .city_reversal_metrics import paired

ARMS = "NBDLHCPFV"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def excursion(ticks):
    # Units: six times a published tick, including the two-sided mean control.
    left = 3 * ticks[3] - sum(ticks[:3])
    right = 3 * ticks[3] - sum(ticks[4:])
    return (2 * median((left, 0, right)), left + right, 2 * left)


def seasonal(book, keys, m, at):
    if add_months(m, -39) < min(book):
        return None
    years = []
    for j in (12, 24, 36):
        end = add_months(m, 3 - j)
        values = [excursion(prices(book, end, k, 7, at)) for k in keys]
        years.append(tuple(map(median, zip(*values, strict=True))))
    return tuple(map(median, zip(*years, strict=True)))


def reversal(ticks, n):
    s = direction(n)
    return bool(s) and (ticks[-1] - 1000) * s > 0 and moves(ticks[:3]) == -s


def decide(n, last, pool, own, placebo):
    s = direction(n)
    current = 6 * (last - 1000)

    def erased(value, i=0):
        return value is not None and (current - value[i]) * s <= 0

    flags = {
        "B": erased(pool),
        "D": True,
        "L": pool is not None and pool[0] * s > 0,
        "H": erased(pool, 1),
        "C": erased(own),
        "P": erased(placebo),
        "F": erased(pool, 2),
        "V": pool is not None,
    }
    return {"N": n, **{a: -n / 2 if q else n for a, q in flags.items()}}


def replay(windows, clock, book, ids, train):
    own, other = book
    keys = sorted(other[min(other)]["ticks"])
    if set(keys) & set(ids) or (set(keys) | set(ids)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        pool = seasonal(other, keys, m, at)
        placebo = seasonal(other, keys, add_months(m, -6), at)
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            ticks = prices(own, m, k, 4, at) if add_months(m, -3) >= min(own) else None
            if ticks and reversal(ticks, n):
                local = seasonal(own, [k], m, at)
                p = decide(n, ticks[-1], pool, local, placebo)
            cells[k] = {**project(c, p), "matched": placebo is not None}
        rows.append({"origin": w["origin"], "cities": cells})
    for w in rows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        for k, c in w["cities"].items():
            s = c["forecast_sign"]["N"]
            if s * c["forecast_sign"]["D"] < 0:
                after = prices(own, add_months(m, 3), k, 3, info["label_ready"])
                c["retraced"] = moves(after) == -s
    return rows


def audit(rows):
    by = defaultdict(list)
    dates = Counter()
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            if "retraced" not in c:
                continue
            for a in ARMS[1:]:
                if c["forecast_sign"][a] != c["forecast_sign"]["N"]:
                    by[a].append(c)
                    if c["matched"]:
                        by[a + "_matched"].append(c)
                    if a == "B":
                        dates[w["origin"][:7]] += 1
                        events.append(
                            [w["origin"], k, c["forecast_sign"][a], c["observed_sign"]]
                        )
    return {
        "arms": {
            a: {
                **paired(cs, a[0], "N"),
                "retraced": sum(c["retraced"] for c in cs),
                "both": sum(
                    c["retraced"] and c["forecast_sign"][a[0]] == c["observed_sign"]
                    for c in cs
                ),
            }
            for a, cs in by.items()
        },
        "months": dict(dates),
        "events": events,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
