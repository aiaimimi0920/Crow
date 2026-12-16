"""Match a published mortgage quarter to sovereign yields without forward filling."""

from bisect import bisect_left
from collections import Counter
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_bankrotation import periods
from .city_resale_flatfill import history
from .city_resale_mortgagecost import snapshot
from .city_resale_yearmean import update


def signals(before, now, live, mortgage_change):
    lag = now - before - mortgage_change > 2
    more = live - now > 1
    total = live - before - mortgage_change > 2
    return lag, more, total


def classify(short, long):
    a, b, c = (x and y for x, y in zip(short, long, strict=True))
    choices = a and b, a, b, short[0] and short[1], c
    return "".join(k for k, v in zip("PABCD", choices, strict=True) if v)


def match(curve, days, last, issue):
    if last is None or not last["prior"]:
        return None
    t = date.fromisoformat(issue)
    pos = bisect_left(days, t)
    if pos < 21 or (t - days[pos - 1]).days > 14:
        return None

    def month(r):
        q = r["quarter"]
        start = date(int(q[:4]), 3 * int(q[-1]), 1)
        stop = add_months(start, 1)
        if stop > t or r["by"] >= issue:
            raise ValueError("unpublished quarter")
        return days[bisect_left(days, start) : bisect_left(days, stop)]

    prior = last["prior"]
    p, q = month(prior), month(last)
    if min(len(p), len(q)) < 15:
        return None
    recent = days[pos - 21 : pos]
    change = last["bp"] - prior["bp"]
    levels = [
        [median(curve[d][j] for d in group) for group in (p, q, recent)] for j in (5, 7)
    ]
    checks = [signals(a, b, c, change) for a, b, c in levels]
    return {
        "q": last["quarter"],
        "p": prior["quarter"],
        "bp_change": change,
        "publication": [prior["by"], last["by"]],
        "as_of": str(recent[-1]),
        "levels": levels,
        "checks": checks,
        "flags": classify(*checks),
    }


def replay(g, cal, lag, series, curve):
    days = sorted(curve)
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        rate = snapshot(series, w["origin"], w["issued_on"], "strict")
        info = match(curve, days, rate, w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            on = c["broad_stall"]
            flags = info["flags"] if on and info else ""
            cells[k] = {
                **update(c, flags),
                "broad_stall": on,
                "support_key": c["support_key"],
            }
        tape.append({**w, "cities": cells, "funding": info})
    return tape


def audit(seq, members):
    active: Counter = Counter()
    first: Counter = Counter()
    contribution: Counter = Counter()
    by_release: Counter = Counter()
    by_signal: Counter = Counter()
    seen = set()
    ledger = []
    for w in seq:
        info = w["funding"]
        for k in members:
            c = w["cities"][k]
            if not c["broad_stall"]:
                continue
            active["eligible"] += 1
            if not info:
                continue
            active["matched"] += 1
            p, q = info["p"], info["q"]
            gain = -c["observed_sign"]
            by_release[q] += gain
            by_signal[q, tuple(v for row in info["checks"] for v in row)] += gain
            for a in c["flags"]:
                if (k, q, a) not in seen:
                    seen.add((k, q, a))
                    first[a] += gain
                    first[a + "_n"] += 1
            if "P" in c["flags"]:
                active["net"] += gain
                if "other_targets" in periods(w):
                    active["outside"] += gain
                for quarter in (p, q):
                    contribution[quarter] += gain
                ledger.append([w["origin"], k, q, gain])
    return {
        "counts": active,
        "first": first,
        "contribution": contribution,
        "ledger": ledger,
        "drop": active["net"] - max([0, *contribution.values()]),
        "release_upper": sum(max(0, v) for v in by_release.values()),
        "signal_upper": sum(max(0, v) for v in by_signal.values()),
    }
