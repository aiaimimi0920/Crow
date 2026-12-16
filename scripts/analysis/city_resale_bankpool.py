"""Borrow a common sign-conditional split rate, not pair-specific nearest neighbours."""

from collections import Counter, defaultdict, deque
from datetime import date
from fractions import Fraction
from statistics import mean

from .city_resale_bankfork import settle
from .city_resale_citybank_source import CITIES
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK

HALF = Fraction(1, 2)


def summarize(w, cal, m, at, donors):
    prior = {**w, "features": w["calls"]}
    t, pools = settle(prior, cal, m, at, donors)
    return t, {
        h: (len(ids), b, Fraction(sum(y[k] == -h for k in ids), len(ids)))
        for h, (ids, y, b) in pools.items()
    }


def rates(values):
    if len(values) != 12:
        raise ValueError("incomplete analogue set")
    return [mean(v[i] for v in values) for i in (1, 2)]


def plans(book, calls, donors, pairs):
    history_rows = {h: {t: v[h] for t, v in reversed(book) if h in v} for h in (-1, 1)}
    by = defaultdict(list)
    for i, j, info in pairs:
        if not info:
            continue
        h = calls[i]
        if not h or calls[j] != h or len(book) != 36:
            raise ValueError("misaligned pair history")
        baseline = rates([history_rows[h][t] for t, _ in info["selected"]])
        if baseline[0] != Fraction(info["b"]):
            raise ValueError("unmatched prior rate")
        by[h].append((i, j, baseline))
    out = []
    months = {}
    for h, items in by.items():
        n = sum(calls[k] == h for k in donors)
        pool = history_rows[h]
        ids = sorted(pool, key=lambda t: abs(n - pool[t][0]))[:12]
        months[str(h)] = {"count": n, "P": ids, "D": list(pool)[:12]}
        matched = rates([pool[t] for t in ids])
        recent = rates(list(pool.values())[:12])
        avg = [mean(v[l] for _, _, v in items) for l in (0, 1)]
        for i, j, b in items:
            out.append((i, j, h, {"P": matched, "B": b, "C": avg, "D": recent}))
    return out, months


def signals(batch):
    by = defaultdict(list)
    for i, j, h, arms in batch:
        for k, r in ((i, -h), (j, h)):
            by[k].append({a: (d, r * s) for a, (s, d) in arms.items()})
    rows = {}
    for k, data in by.items():
        rates = {a: [mean(v[a][i] for v in data) for i in (0, 1)] for a in "PBCD"}
        rows[k] = {
            "actions": "".join(a for a, (d, r) in rates.items() if d + r / 4 > HALF),
            "n": len(data),
            "terms": {a: list(map(str, v)) for a, v in rates.items()},
        }
    return rows


def replay(g, cal, lag, prior):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    if (
        len(donors) != 35
        or set(donors).intersection(CITIES)
        or set(donors).intersection(g["groups"]["primary"])
    ):
        raise ValueError("overlapping training pool")
    tape = []
    book = deque(maxlen=36)
    cursor = 19
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < i and ready(tape[cursor], m, at, cal):
            book.append(summarize(tape[cursor], cal, m, at, donors))
            cursor += 1
        last, pair_list = prior[t]
        if last != (book[-1][0] if book else None):
            raise ValueError("maturity drift")
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        batch, months = plans(book, calls, donors, pair_list)
        rows = signals(batch)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        fits = [
            [i, j, {"scores": {a: rate[0] for a, rate in arms.items()}}]
            for i, j, _, arms in batch
        ]
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "calls": calls,
                "months": months,
                "fits": fits,
            }
        )
    return tape


def frontier(results, arm):
    """Sweep exact crossings. Exits precede scoring at equality, entries follow."""
    values = Counter()
    events = defaultdict(list)
    for stage, z in results.items():
        for group in z["signal"]:
            key = stage + ":" + group
            values[key] = 0
            for row in z["audit"][group]["ledger"]:
                d, r = map(Fraction, row["terms"][arm])
                if d > HALF:
                    values[key] += row["net"]
                if r and 0 <= (x := (HALF - d) / r) <= HALF:
                    events[x].append((key, row["net"], r > 0))
    events[Fraction(0)]
    events[HALF]
    tests = []
    points = sorted(events)
    for i, x in enumerate(points):
        if x:
            for k, net, enter in events[x]:
                if not enter:
                    values[k] -= net
        tests.append([str(x), dict(values)])
        if x < HALF:
            for k, net, enter in events[x]:
                if enter:
                    values[k] += net
            tests.append([str((x + points[i + 1]) / 2), dict(values)])
    return {
        "tests": tests,
        "maximum": {k: max(v[k] for _, v in tests) for k in values},
        "joint": max(min(v.values()) for _, v in tests),
    }
