"""Pre-issue split estimates from dated, disjoint two-city analogues."""

from collections import Counter, defaultdict, deque
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_bankwithin import pairs
from .city_resale_citybank_source import CITIES
from .city_resale_flatfill import history
from .city_resale_localbond import interval
from .city_resale_origintrace import apply
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def features(a, h, ticks):
    changes = [v - 1000 for v in ticks]
    return (
        abs(Decimal(str(a))),
        Decimal(h * sum(changes)) / 5,
        Decimal(h * changes[-1] * 3) / 5,
    )


def distances(x, pool):
    return {
        k: sum(abs(u - v) for u, v in zip(x, y, strict=True)) for k, y in pool.items()
    }


def closest(left, right):
    if left.keys() != right.keys() or len(left) < 2:
        raise ValueError("two distinct donors required")
    # Only the cheapest right donor(s) not already taken by the left can win.
    low = min(right.values())
    first = [k for k, d in right.items() if d == low]
    best = None
    winners = []
    for i, x in left.items():
        small = (
            low
            if len(first) > 1 or first[0] != i
            else min(d for k, d in right.items() if k != i)
        )
        cost = x + small
        if best is None or cost < best:
            winners = []
            best = cost
        if cost == best:
            winners.extend((i, j) for j, d in right.items() if j != i and d == small)
    return best, winners


def settle(w, cal, m, at, donors):
    start = date.fromisoformat(w["origin"]).replace(day=1)
    target = [add_months(start, i) for i in range(1, 7)]
    if target[-1] >= m or any(cal[d][0] >= at for d in target):
        raise ValueError("premature bank training")
    outcomes = {}
    for k in donors:
        v = prod(cal[d][1][k] for d in target) - 10**18
        outcomes[k] = (v > 0) - (v < 0)
    by = {}
    for h in (-1, 1):
        pool = {k: w["features"][k] for k in donors if w["calls"][k] == h}
        if len(pool) < 2:
            continue
        counts = Counter(outcomes[k] for k in pool)
        b = Fraction(2 * counts[-1] * counts[1], len(pool) * (len(pool) - 1))
        by[h] = (pool, outcomes, b)
    return w["origin"], by


def estimate(book, x, y, h):
    if len(book) != 36:
        return None
    samples = []
    for t, by in reversed(book):
        if h in by:
            pool, labels, b = by[h]
            d, ids = closest(distances(x, pool), distances(y, pool))
            samples.append((d, t, ids, labels, b))
    if len(samples) < 12:
        return None
    chosen = sorted(samples, key=lambda v: v[0])[:12]
    q = l = r = base = Fraction()
    for _, _, ids, labels, b in chosen:
        q += Fraction(sum(labels[i] * labels[j] < 0 for i, j in ids), len(ids))
        l += Fraction(sum(labels[i] == -h for i, j in ids), len(ids))
        r += Fraction(sum(labels[j] == -h for i, j in ids), len(ids))
        base += b
    return {
        "selected": [[t, len(ids)] for _, t, ids, _, _ in chosen],
        **{k: str(v / 12) for k, v in zip("qlrb", (q, l, r, base), strict=True)},
    }


def ballots(rows):
    by = defaultdict(list)
    for i, j, h, x, y, v in rows:
        split = Fraction(v["q"]) > Fraction(1, 2)
        for k, a, b, side, other, bank in (
            (i, x, y, "l", "r", h < 0),
            (j, y, x, "r", "l", h > 0),
        ):
            p = Fraction(v[side])
            tests = (
                split and bank,
                split and a < b,
                split and p > Fraction(v[other]),
                2 * p > 1,
            )
            by[k].append(
                "".join(key for key, test in zip("PBCD", tests, strict=True) if test)
            )
    return {
        k: {
            "n": len(seq),
            "actions": "".join(
                a for a in "PBCD" if 2 * sum(a in s for s in seq) > len(seq)
            ),
        }
        for k, seq in by.items()
    }


def replay(g, cal, lag, quotes):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    if (
        len(donors) != 35
        or set(donors).intersection(CITIES)
        or set(donors).intersection(g["groups"]["primary"])
    ):
        raise ValueError("training overlap")
    book = deque(maxlen=36)
    cursor = 19
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        m = months[-1]
        at = date.fromisoformat(w["issued_on"])
        t = w["origin"]
        now = quotes[t]
        if now and now["last"] >= w["issued_on"]:
            raise ValueError("unclosed quote")
        while cursor < i and ready(tape[cursor], m, at, cal):
            book.append(settle(tape[cursor], cal, m, at, donors))
            cursor += 1
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        data = {
            k: features(
                c["forecast_pct"]["A"], calls[k], [cal[d][1][k] for d in months]
            )
            for k, c in w["cities"].items()
        }
        old = str(add_months(date.fromisoformat(t), -12))
        if i >= 12 and tape[i - 12]["origin"] != old:
            raise ValueError("wrong annual quote")
        tests = []
        ledger = []
        for a, b, u, v in pairs(calls, now, quotes.get(old)):
            if u == v:
                continue
            left, right = (a, b) if u > 0 else (b, a)
            h = calls[left]
            x, y = data[left], data[right]
            info = estimate(book, x, y, h)
            if info:
                tests.append((left, right, h, x[0], y[0], info))
            ledger.append([left, right, info])
        rows = ballots(tests)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "calls": calls,
                "features": data,
                "last": book[-1][0] if book else None,
                "pairs": ledger,
            }
        )
    return tape


def audit(tape, start="", omit=None):
    counts = {tag: Counter() for tag in ("scored", "alert")}
    series = []
    for w in tape:
        if w["origin"] < start:
            continue
        losses = []
        for i, j, info in w["pairs"]:
            if not info or omit in (i, j):
                continue
            a, b = (w["cities"][k] for k in (i, j))
            h = w["calls"][i]
            x, y = (-h * c["observed_sign"] for c in (a, b))
            split = int(x * y < 0)
            q, base = (float(Fraction(info[k])) for k in ("q", "b"))
            losses.append([(p - split) ** 2 for p in (q, base, 0)])
            for tag, z in counts.items():
                if tag == "alert" and 2 * Fraction(info["q"]) <= 1:
                    continue
                z["n"] += 1
                z["ceiling"] += max(x, y)
                if not x * y:
                    z["flat"] += 1
                elif split:
                    z["split"] += 1
                    z["bank"] += int(x == -h)
                    for key, u, v in (
                        (
                            "price",
                            abs(b["forecast_pct"]["A"]),
                            abs(a["forecast_pct"]["A"]),
                        ),
                        ("risk", Fraction(info["l"]), Fraction(info["r"])),
                    ):
                        z[key] += int((u - v) * x > 0)
                        z[key + "_ties"] += int(u == v)
                else:
                    z["wrong" if x == 1 else "right"] += 1
        if losses:
            p, b, c = [sum(col) / len(col) for col in zip(*losses, strict=True)]
            series.append([p, b - p, c - p])
        else:
            series.append(None)
    return {**counts, "brier": interval(series)}
