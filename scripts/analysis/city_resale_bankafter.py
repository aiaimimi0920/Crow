"""Separate same-session co-movement from next-session performance."""

from bisect import bisect_left
from datetime import date
from fractions import Fraction
from itertools import pairwise
from statistics import mean, median

from .city_resale_banktrade_source import BANK
from .city_resale_daycapture import sign
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def contrast(shares, wins):
    mid = median(shares)
    low = []
    high = []
    for r, v in zip(shares, wins, strict=True):
        if r > mid:
            high.append(v)
        elif r < mid:
            low.append(v)
    return [len(high), sum(high), len(low), sum(low)]


def spread(row):
    h, u, l, v = row
    return Fraction(u, h) - Fraction(v, l) if h and l else Fraction(0)


def session(days, sector, broad):
    shares = [Fraction(sector[d][1]) / Fraction(broad[d][1]) for d in days]
    wins = [
        sign(sector[b][0] * broad[a][0] - sector[a][0] * broad[b][0])
        for a, b in pairwise(days)
    ]
    return {"after": contrast(shares[:-1], wins), "same": contrast(shares[1:], wins)}


def observe(w, dates, data):
    q = w["plans"]
    if "skip" in q:
        return q
    i = bisect_left(dates, date.fromisoformat(w["issued_on"]))
    days = dates[i - 64 : i]
    if len(days) != 64 or str(days[0]) != q["start"] or str(days[-1]) != q["stop"]:
        raise ValueError("different trading window")
    return {
        "start": q["start"],
        "stop": q["stop"],
        "bank": session(days, data[BANK], data["399317"]),
        "property": session(days, data["399393"], data["399317"]),
    }


def flags(j, tick, q):
    if not j or "skip" in q:
        return ""

    def against(name):
        return tuple(j * sign(spread(q[tag][name])) < 0 for tag in ("property", "bank"))

    a, b = against("after")
    own = (tick - 1000) * j < 0 and 6 * abs(tick - 1000) / 10 > abs(j)
    yes = (
        a and b and own,
        a and own,
        b and own,
        own,
        all(against("same")) and own,
        a and b,
        a or b,
    )
    return "".join(k for k, v in zip("PABCDVW", yes, strict=True) if v)


def replay(g, cal, lag, dates, data):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = observe(w, dates, data)
        cells = {}
        for k, c in w["cities"].items():
            actions = flags(c["forecast_pct"]["J"], cal[m][1][k], q)
            cells[k] = update(c, actions)
        tape.append({**w, "plans": q, "cities": cells})
    return tape


def describe(tape):
    valid = [w["plans"] for w in tape if "skip" not in w["plans"]]
    result: dict[str, dict] = {}
    for tag in ("property", "bank"):
        result[tag] = {}
        for name in ("after", "same"):
            vals = [spread(q[tag][name]) for q in valid]
            result[tag][name] = {
                "n": len(vals),
                "positive": sum(v > 0 for v in vals),
                "mean": float(mean(vals)),
            }
    return result


def breakdown(seq, members):
    cells = [
        w["cities"][k] for w in seq for k in members if "C" in w["cities"][k]["flags"]
    ]
    result = {}
    for count in (0, 1, 2):
        subset = [c for c in cells if sum(a in c["flags"] for a in "AB") == count]
        result[str(count)] = {
            "n": len(subset),
            "wrong": sum(
                c["forecast_sign"]["J"] * c["observed_sign"] == -1 for c in subset
            ),
        }
    return result


def stronger(z):
    scores = z["all"]["scores"]
    return all(scores["P"]["hits"] > scores[a]["hits"] for a in "CD")
