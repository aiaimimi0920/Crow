"""Sector rotation during broad gains: price ratios, not same-day turnover."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import pairwise

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error
from .city_resale_banktrade import snapshot
from .city_resale_banktrade_source import BANK
from .city_resale_flatfill import history
from .city_resale_yearmean import update

CODES = {"B": BANK, "M": "399317", "R": "399393"}


def rotation(ratios):
    b, m, r = (ratios[k] for k in "BMR")
    order = sorted(ratios, key=ratios.__getitem__, reverse=True)
    rank = order[0]
    for x, y in pairwise(order):
        rank += ("=" if ratios[x] == ratios[y] else ">") + y
    mixed = b > m > r
    tests = mixed, b > r, m > r, mixed and r < 1, True
    return rank, "".join(k for k, v in zip("PABCD", tests, strict=True) if v)


def observe(dates, data, issued):
    span = snapshot(dates, data, issued)
    if "skip" in span:
        return span
    start, end = (date.fromisoformat(span[t]) for t in ("start", "stop"))
    ratios = {
        k: Fraction(data[c][end][0]) / Fraction(data[c][start][0])
        for k, c in CODES.items()
    }
    rank, flags = rotation(ratios)
    return {"start": str(start), "stop": str(end), "rank": rank, "flags": flags}


def eligible(h, support):
    if h != 1 or not support:
        return False
    current = support[1]
    numerator, denominator = current["raw"]
    n = current["cities"]
    return 2 * current["positive"] > n and 2 * numerator >= n * denominator


def replay(g, cal, lag, dates, data):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        quote = observe(dates, data, w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            key = c["support_key"]
            support = w["support"][key] if key is not None else None
            on = eligible(c["forecast_sign"]["J"], support)
            flags = quote.get("flags", "") if on else ""
            cells[k] = {**update(c, flags), "support_key": key, "broad_stall": on}
        tape.append({**w, "rotation": quote, "cities": cells})
    return tape


def periods(w):
    origin = date.fromisoformat(w["origin"]).replace(day=1)
    yield "all"
    if not w["reference_month"].startswith("2021-"):
        yield "other_prices"
    if not any(add_months(origin, i).year == 2021 for i in range(1, 7)):
        yield "other_targets"


def audit(seq, members):
    ledger = []
    missing: Counter = Counter()
    totals: dict[str, dict] = {}
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if not c["broad_stall"]:
                continue
            q = w["rotation"]
            if "skip" in q:
                missing[q["skip"]] += 1
                continue
            gain = -c["observed_sign"]
            delta = error(c, "D") - error(c, "J")
            ledger.append([w["origin"], k, q["rank"], c["flags"], gain, delta])
            for tag in periods(w):
                t = totals.setdefault(
                    tag,
                    {
                        "arms": Counter(),
                        "ranks": defaultdict(Counter),
                        "months": defaultdict(set),
                    },
                )
                for a in c["flags"]:
                    t["arms"][a] += gain
                r = q["rank"]
                t["ranks"][r].update(rows=1, net=gain, loss_delta=delta)
                t["months"][r].add(w["reference_month"])
    for t in totals.values():
        t["months"] = {k: sorted(v) for k, v in t["months"].items()}
        t["upper"] = sum(max(0, v["net"]) for v in t["ranks"].values())
    return {"missing": missing, "ledger": ledger, "totals": totals}
