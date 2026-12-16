"""City-level demand from YTD snapshots, with coupled rounding bounds."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from itertools import product
from math import prod

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired
from .city_weekly_turnover import CITIES
from .run_city_resale_turnspan_source import TARGETS

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def bounds(fact):
    _, _, amount, rate = fact
    corners = []
    for a, b in product((-1, 1), repeat=2):
        actual = Fraction(2 * amount + a, 2)
        base = actual * 200 / (200 + 2 * rate + b)
        corners.append((base, actual - base))
    return [(min(x), max(x)) for x in zip(*corners, strict=True)]


def change(now, old):
    (base_min, _), (low, high) = bounds(now)
    (_, base_max), (prev_low, prev_high) = bounds(old)
    if base_min <= base_max or now[2] - old[2] <= 1:
        return None
    diff = Fraction(now[2] * now[3], 100 + now[3]) - Fraction(
        old[2] * old[3], 100 + old[3]
    )
    return int(low > prev_high) - int(high < prev_low), int(diff > 0) - int(diff < 0)


def evidence(series, k):
    latest = series[0]["cities"].get(k)
    if not latest:
        return "missing_city", None
    signal = {"week": latest[1], "year": latest[3], "safe": 0, "center": 0}
    earlier = series[-1]
    if not earlier:
        return "no_start", signal
    old = earlier["cities"].get(k)
    if not old:
        return "no_city_start", signal
    delta = change(latest, old)
    if delta is None:
        return "nonpositive_bound", signal
    verified = all(row and k in row["cities"] for row in series[:-1])
    if verified:
        total = sum(row["cities"][k][0] for row in series[:-1])
        if abs(total - 10 * (latest[2] - old[2])) > 12:
            return "conflict", signal
    signal.update(safe=delta[0], center=delta[1])
    return "checked" if verified else "unchecked", signal


def window(rows, code, day):
    anchor = rows[code]
    if anchor["ready"] >= day or anchor["end"] > day:
        raise ValueError("unavailable anchor")
    if day - anchor["end"] > timedelta(days=14):
        return None
    out = [anchor]
    for j in range(1, 5):
        end = anchor["end"] - timedelta(weeks=j)
        batch = [
            r
            for r in rows.values()
            if r["end"] == end
            and end.year == anchor["end"].year
            and r["vendor"] == anchor["vendor"]
            and r["ready"] < day
        ]
        out.append(max(batch, key=lambda r: (r["listed"], r["code"]), default=None))
    return out


def decide(d, seq, signal, checked):
    price = (prod(seq[-3:]) - 10**9) * d > 0
    fast = (prod(seq[-6:]) - prod(seq[:6])) * d > 0
    oppose = d * signal["safe"] < 0
    week = d * signal["week"] < 0
    annual = d * signal["year"] > 0
    base = price and fast and oppose and week and annual
    return {
        "B": base,
        "A": price and fast and oppose and annual,
        "C": price and oppose and week and annual,
        "Y": price and fast and oppose and week,
        "H": base and checked,
        "P": price and fast and week and annual,
        "R": price and fast and d * signal["center"] < 0 and annual,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, series) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            status, signal = series.get(t[:7], {}).get(k, ("no_anchor", None))
            if signal:
                seq = prices(pair[0], m, k, 12, info["issued_on"])
                flags = decide(d, seq, signal, status == "checked")
                p.update({a: -d / 2 for a, v in flags.items() if v})
            cells[k] = {
                **project(c, p),
                "year_end": str(m)[:7],
                "span": status,
                "volume": signal,
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    status = Counter()
    signals = []
    for w in rows:
        t = w["origin"]
        if not "2022" <= t < "2026":
            continue
        for k, c in w["cities"].items():
            if k not in TARGETS:
                continue
            group = "original" if k in CITIES else "extra"
            status[c["span"]] += 1
            by[k].append(c)
            by[group].append(c)
            if t[:4] != "2024":
                by[group + "_omit_2024"].append(c)
            if c["volume"]:
                v = c["volume"]
                signals.append([t, k, c["span"], v["safe"], v["center"]])
    return {
        **yearly.audit(rows),
        "availability": dict(status),
        "signals": signals,
        "focus": {
            k: {a: paired(cs, a, "D") for a in ARMS if a not in "ND"}
            for k, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        by = g["all"]["audit"]["focus"]
        for tag in ("original", "extra"):
            if tag not in by:
                continue
            z = by[tag]["B"]
            checks[name + "_" + tag] = (
                z["net"] > 0
                and z["mae_delta_pp"] <= 0
                and by[tag + "_omit_2024"]["B"]["net"] > 0
            )
            keys = [
                k for k in TARGETS if k in by and (k in CITIES) == (tag == "original")
            ]
            checks[name + "_" + tag + "_omit_city"] = all(
                z["net"] > by[k]["B"]["net"] for k in keys
            )
    return {}
