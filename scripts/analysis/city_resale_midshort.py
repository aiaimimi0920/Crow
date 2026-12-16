"""Look for shared shortfalls halfway through still-open J calls."""

from collections import Counter
from decimal import Decimal
from fractions import Fraction
from itertools import accumulate
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def warnings(old, now, ticks):
    f, j = Decimal(str(old)), Decimal(str(now))
    if f * j <= 0:
        return None
    h = 1 if j > 0 else -1
    twice = h * Decimal(prod(ticks) - 10**9) / 5_000_000
    return h, abs(f) - twice > abs(j), -twice > abs(j), abs(f) > twice


def action(k, signals, pools):
    if k not in signals:
        return "", None
    h, p, b, c = signals[k]
    peers = []
    for pool in pools:
        rows = [s for u, s in signals.items() if u in pool and u != k and s[0] == h]
        peers.append([len(rows), *(sum(s[i] for s in rows) for i in (1, 2, 3))])

    def confirm(i):
        return all(r[0] >= 3 and 2 * r[i] > r[0] for r in peers)

    yes = p and confirm(1), p, b and confirm(2), c and confirm(3), confirm(1)
    return "".join(a for a, v in zip("PABCD", yes, strict=True) if v), peers


def replay(g, cal, lag):
    pools = [set(g["groups"][p]) for p in ("joint", "market16")]
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        signals = {}
        old = None
        if i >= 19 + 3 + lag:
            old = g["windows"][i - 3 - lag]
            if (
                old["origin"][:7] != str(add_months(months[0], -1))[:7]
                or old["issued_on"] >= w["issued_on"]
            ):
                raise ValueError("incorrect halfway clock")
            for k, c in w["cities"].items():
                row = warnings(
                    old["cities"][k]["forecast_pct"]["J"],
                    c["forecast_pct"]["J"],
                    [cal[m][1][k] for m in months],
                )
                if row is not None:
                    signals[k] = row
        cells = {}
        for k, c in w["cities"].items():
            flags, peers = action(k, signals, pools)
            cells[k] = {**update(c, flags), "peers": peers}
        plans = {"old_origin": old["origin"] if old else None}
        tape.append({**w, "cities": cells, "plans": plans})
    return tape


def ceiling(rows):
    # A common threshold sweeps from unanimous warnings down to zero support.
    net: Counter[Fraction] = Counter()
    for _, c, v in rows:
        peers = c["peers"]
        if "A" in c["flags"] and all(r[0] >= 3 for r in peers):
            net[min(Fraction(r[1], r[0]) for r in peers)] += v
    return max(accumulate((net[q] for q in sorted(net, reverse=True)), initial=0))


def tally(rows):
    years: dict[str, list[int]] = {}
    saved = lost = 0
    for t, _, v in rows:
        pair = years.setdefault(t[:4], [0, 0])
        pair[0] += v > 0
        pair[1] += v < 0
        saved += v > 0
        lost += v < 0
    return {"n": len(rows), "saved": saved, "lost": lost, "by_year": years}


def breakdown(rows):
    return {
        "eligible": len(rows),
        "ceiling": ceiling(rows),
        **{a: tally([r for r in rows if a in r[1]["flags"]]) for a in "PABCD"},
        **{
            a + "-" + b: tally(
                [r for r in rows if a in r[1]["flags"] and b not in r[1]["flags"]]
            )
            for a, b in ("PB", "BP")
        },
    }


def audit(seq, members):
    result = {}
    for h, side in [(1, "up"), (-1, "down")]:
        rows = [
            (w["origin"], c, -h * c["observed_sign"])
            for w in seq
            for k, c in w["cities"].items()
            if k in members and c["peers"] is not None and c["forecast_sign"]["J"] == h
        ]
        rest = [r for r in rows if r[0][:4] not in ("2014", "2021")]
        result[side] = {"all": breakdown(rows), "rest": breakdown(rest)}
    return result


def net(info, tag):
    return sum(v[tag]["P"]["saved"] - v[tag]["P"]["lost"] for v in info.values())
