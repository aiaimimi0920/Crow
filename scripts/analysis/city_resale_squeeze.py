"""Test steep turnover changes against the last two observed half-years."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_squeeze_source import FIELDS
from .city_reversal_metrics import paired

ARMS = "NBDAWTPS"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(source):
    if source["fields"] != FIELDS:
        raise ValueError("unexpected area fields")
    editions = {}
    for r in source["reports"]:
        if r["status"] != "candidate":
            continue
        t = r["date"][:7]
        if (
            r["end"] > r["issued"]
            or max(r[k] for k in ("visible", "date", "linked", "issued")) >= t + "-12"
        ):
            raise ValueError("late weekly report")
        rank = tuple(r[k] for k in ("end", "issued", "visible", "id"))
        if t not in editions or rank > editions[t][0]:
            editions[t] = (rank, r)
    return {t: r for t, (_, r) in editions.items()}


def calendar(early, other, late):
    data = {}
    for t, r in early.items():
        data[t] = {
            "boc": {
                k: (y, None)
                for k, (w, a, d, b, y) in r["rows"].items()
                if min(w, d) > 0 and None not in (a, b, y)
            }
        }
    for t, r in other.items():
        data.setdefault(t, {})["sw"] = {
            k: (10 * y, 10 * annual)
            for k, (w, wy, y, prev, area, ay, annual) in r["rows"].items()
            if min(w, wy, prev, area, ay) > 0
        }
    for t, r in late.items():
        if t in data or r["public"] >= t + "-12":
            raise ValueError("late or overlapping edition")
        data[t] = {
            "gj": {
                k: (10 * v["week"], 10 * v["year"]) for k, v in r["cities"].items() if v
            }
        }
    return data


def opposite(pair, s, *, extreme=True):
    if pair is None or s == 0:
        return False
    y, annual = pair
    if annual is not None and annual * s >= 0:
        return False
    if not extreme:
        return s * y < 0
    return y <= -500 if s > 0 else y >= 1000


def apply(n, ticks, cur, lag, alt):
    s = direction(n)
    p = dict.fromkeys(ARMS, n)
    if not s:
        return p
    if len(ticks) != 12:
        raise ValueError("need a complete price year")
    old, new = prod(ticks[:6]), prod(ticks[6:])
    trend = s * (old * new - 10**36) > 0
    slow = trend and s * (new - old) < 0
    shock = opposite(cur, s)
    flags = {
        "B": slow and shock,
        "D": shock,
        "A": cur is not None and slow,
        "W": slow and opposite(cur, s, extreme=False),
        "T": shock and trend,
        "P": slow and opposite(lag, s),
        "S": slow and opposite(alt, s),
    }
    for a, v in flags.items():
        if v:
            p[a] = -n / 2
    return p


def replay(windows, clock, book, ids, train):
    own, data = book
    rows = []
    for w in windows:
        t = w["origin"][:7]
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        prev = str(add_months(date.fromisoformat(t + "-01"), -1))[:7]
        source = "gj" if t >= "2022-01" else "boc"
        cells = {}
        for k, c in w["cities"].items():
            cur = data.get(t, {}).get(source, {}).get(k)
            lag = data.get(prev, {}).get(source, {}).get(k)
            sw = data.get(t, {}).get("sw", {}).get(k)
            n = c["forecast_pct"]["N"]
            if cur or lag or sw:
                ticks = prices(own, m, k, 12, info["issued_on"])
                p = apply(n, ticks, cur, lag, cur if source == "gj" else sw)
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
    by = defaultdict(list)
    months = defaultdict(list)
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            for src in (c.get("source"), "sw" if c.get("sw") else None):
                if not src:
                    continue
                a = "S" if src == "sw" else "B"
                by[src].append((k, c))
                if c["forecast_sign"][a] != c["forecast_sign"]["N"]:
                    months[src, t].append((k, c))

    def summary(src, items):
        a = "S" if src == "sw" else "B"
        cs = [c for _, c in items]
        return {
            **paired(cs, a, "N"),
            "outside": paired([c for k, c in items if k != "北京"], a, "N"),
            "up": paired([c for c in cs if c["observed_sign"] == 1], a, "N"),
            "down": paired([c for c in cs if c["observed_sign"] == -1], a, "N"),
            "controls": {b: paired(cs, b, "N") for b in "DAWT"} if a == "B" else {},
        }

    return {
        "by_source": {s: summary(s, v) for s, v in by.items()},
        "months": {
            s + "_" + t: {"cities": [k for k, _ in v], **summary(s, v)}
            for (s, t), v in months.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "AWTP":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for src in ("boc", "sw", "gj"):
        z = g["audit"]["by_source"][src]
        checks[src] = z["net"] > 0 and z["outside"]["net"] > 0
    return {}
