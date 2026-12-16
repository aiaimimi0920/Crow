"""Separate city-specific price extremes from broad moves before using turnover."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_squeeze import opposite
from .city_reversal_metrics import paired

ARMS = "NBDSWAFTL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
YEAR = 10**36


def market_limit(peers, m, at):
    if add_months(m, -11) < min(peers):
        return None
    if any(peers[add_months(m, -i)]["public_by_day"] > at for i in range(12)):
        return None
    changes = sorted(
        abs(prod(prices(peers, m, k, 12, at)) - YEAR) for k in peers[m]["ticks"]
    )
    if len(changes) not in (16, 52):
        raise ValueError("unexpected comparison set")
    mid = len(changes) // 2
    return changes[mid - 1] + changes[mid]


def apply(n, ticks, limit, lag, cur, alt):
    s = direction(n)
    if len(ticks) != 12:
        raise ValueError("incomplete price year")
    old, new = prod(ticks[:6]), prod(ticks[6:])
    delta = old * new - YEAR
    aligned = s * delta > 0
    slow = aligned and s * (new - old) < 0
    deep = limit is not None and abs(delta) > limit
    shock = opposite(cur, s)
    flags = {
        "B": deep and slow and shock,
        "D": slow and shock,
        "S": deep and slow and opposite(alt, s),
        "W": deep and slow and opposite(cur, s, extreme=False),
        "A": deep and slow and cur is not None,
        "F": deep and slow,
        "T": deep and aligned and shock,
        "L": lag is not None and abs(delta) > lag and slow and shock,
    }
    return {a: -n / 2 if flags.get(a) else n for a in ARMS}


def replay(windows, clock, book, ids, train):
    own, peers, data = book
    rows = []
    for w in windows:
        t = w["origin"][:7]
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        limit = market_limit(peers, m, at)
        lag = market_limit(peers, add_months(m, -12), at)
        source = "gj" if t >= "2022-01" else "boc"
        cells = {}
        for k, c in w["cities"].items():
            cur = data.get(t, {}).get(source, {}).get(k)
            sw = data.get(t, {}).get("sw", {}).get(k)
            n = c["forecast_pct"]["N"]
            if add_months(m, -11) >= min(own):
                p = apply(
                    n,
                    prices(own, m, k, 12, at),
                    limit,
                    lag,
                    cur,
                    cur if source == "gj" else sw,
                )
            else:
                p = dict.fromkeys(ARMS, n)
            cells[k] = {
                **project(c, p),
                "source": source if cur else None,
                "sw": sw is not None,
            }
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    groups = defaultdict(list)
    months = defaultdict(list)
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            src = c.get("source")
            if src:
                groups[src].append((k, c))
                if c["forecast_sign"]["D"] != c["forecast_sign"]["N"]:
                    months[t].append((k, c))
            elif c["forecast_sign"]["F"] != c["forecast_sign"]["N"]:
                groups["price_only"].append((k, c))
            if c.get("sw"):
                groups["sw"].append((k, c))

    def summary(items, a):
        cs = [c for _, c in items]
        return {
            **paired(cs, a, "N"),
            "outside": paired([c for k, c in items if k != "北京"], a, "N"),
            "up": paired([c for c in cs if c["observed_sign"] == 1], a, "N"),
            "down": paired([c for c in cs if c["observed_sign"] == -1], a, "N"),
            "cities": [
                k for k, c in items if c["forecast_sign"][a] != c["forecast_sign"]["N"]
            ]
            if a != "F"
            else [],
        }

    return {
        "by_source": {
            s: summary(v, {"sw": "S", "price_only": "F"}.get(s, "B"))
            for s, v in groups.items()
        },
        "months": {
            t: {"before": paired([c for _, c in v], "D", "N"), **summary(v, "B")}
            for t, v in months.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "WAFTL":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for src in ("boc", "sw", "gj"):
        z = g["audit"]["by_source"][src]
        checks[src] = z["net"] > 0 and z["outside"]["net"] > 0
    return {}
