"""Confirm local price reversals using preceding residential land auction premiums."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDPOQLM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def change(a, b):
    return int(b[0] > a[1]) - int(b[1] < a[0])


def trend(data, t, at, lag=2, *, relaxed=False):
    first = date.fromisoformat(t).replace(day=1)
    rows = []
    for i in (2, 1, 0):
        r = data.get(str(add_months(first, -lag - i))[:7])
        if not r or r["ready"] >= at or not (relaxed or r["complete"]):
            return None
        rows.append(r)
    if len({r["scope"] for r in rows}) != 1:
        return None
    a, b, c = (r["band"] for r in rows)
    last = change(b, c)
    return rows[-1]["scope"], last, last if last == change(a, b) else 0


def apply(n, ticks, cur, lag, alt):
    s = direction(n)
    last = (ticks[-1] - 1000) * s < 0
    opp = cur is not None and cur[2] * s < 0
    flags = {
        "B": opp and last,
        "D": opp,
        "P": cur is not None and last,
        "O": cur is not None and cur[1] * s < 0 and last,
        "Q": opp and (prod(ticks) - 10**9) * s < 0,
        "L": lag is not None and lag[2] * s < 0 and last,
        "M": alt is not None and alt[2] * s < 0 and last,
    }
    return {a: -n / 2 if flags.get(a) else n for a in ARMS}


def replay(windows, clock, book, ids, train):
    own, data = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cur = trend(data, t, at)
        lag = trend(data, t, at, 3)
        alt = trend(data, t, at, relaxed=True)
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            if alt or lag:
                p = apply(n, prices(own, m, k, 3, at), cur, lag, alt)
            cells[k] = {**project(c, p), "land": cur}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    groups = defaultdict(list)
    truth = Counter()
    changes = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            if not c.get("land"):
                continue
            scope, _, v = c["land"]
            groups[str(scope)].append(c)
            groups[t[:4]].append(c)
            groups[t].append(c)
            groups["trend_" + str(v)].append(c)
            truth[c["observed_sign"]] += 1
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                changes.append([t, k, v, c["observed_sign"]])
    return {
        "by": {k: paired(cs, "B", "N") for k, cs in groups.items()},
        "truth": dict(truth),
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "POQL":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    by = g["audit"]["by"]
    for src in ("100", "300"):
        checks[src] = src in by and by[src]["net"] > 0
    for name, length in (("year", 4), ("month", 7)):
        best = max(
            (v["net"] for k, v in by.items() if len(k) == length and k[0].isdigit()),
            default=0,
        )
        checks["omit_" + name] = g["pairs"]["B-N"]["net"] > best
    return {}
