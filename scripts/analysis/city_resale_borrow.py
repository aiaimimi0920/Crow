"""Test local first-home loan quotes against national changes and price speed."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDCPGLR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def visible(data, t, at, lag):
    q = data.get(str(add_months(date.fromisoformat(t).replace(day=1), -lag))[:7])
    return q["quotes"] if q and q["ready"] < at else {}


def signals(s, r, slow):
    if not r or not s:
        return {}
    local = r["local"] * s > 0
    relative = (r["local"] - r["market"]) * s > 1
    a, b = r["rate"]
    c, d = r["base"]
    costly = a > d if s > 0 else b < c
    return {
        "B": slow and local and relative,
        "D": local and relative,
        "C": local and slow,
        "P": relative and slow,
        "G": slow and s * r["market"] > 0,
        "R": slow and local and costly,
    }


def replay(windows, clock, book, ids, train):
    own, data = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        now = visible(data, t, at, 2)
        lag = visible(data, t, at, 3)
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = direction(n)
            p = dict.fromkeys(ARMS, n)
            if k in now or k in lag:
                ticks = prices(own, m, k, 6, at)
                slow = s * (prod(ticks[3:]) - prod(ticks[:3])) < 0
                flags = signals(s, now.get(k), slow)
                flags["L"] = signals(s, lag.get(k), slow).get("B", False)
                for a, flag in flags.items():
                    if flag:
                        p[a] = -n / 2
            cells[k] = {**project(c, p), "available": k in now}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    truth = Counter()
    changes = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            if not c.get("available"):
                continue
            truth[c["observed_sign"]] += 1
            by[t].append(c)
            by[k].append(c)
            by[t[:4]].append(c)
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                changes.append([t, k, c["forecast_sign"]["N"], c["observed_sign"]])
    return {
        "by": {k: paired(cs, "B", "N") for k, cs in by.items()},
        "truth": dict(truth),
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "CPGLR":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name, year in [("city", False), ("year", True)]:
        vals = [
            z["net"]
            for k, z in g["audit"]["by"].items()
            if "-" not in k and k.isdigit() == year
        ]
        checks["omit_" + name] = g["pairs"]["B-N"]["net"] > max(vals, default=0)
    return {}
