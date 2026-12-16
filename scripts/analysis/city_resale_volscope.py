"""Price-only breadth controls and the outer envelope of any shared volume tape."""

from collections import Counter
from datetime import date
from itertools import product
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_demandbridge import LOCAL
from .city_resale_flatfill import history
from .city_resale_loadwave import segments
from .city_resale_yearmean import update

STAGES = ("initial", "revision")


def breadth(cal, t, keys):
    m = date.fromisoformat(t).replace(day=1)
    months = [add_months(m, j) for j in range(-7, -1)]
    if not all(q in cal for q in months):
        return {}
    if any(str(cal[q][0]) >= t for q in months):
        raise ValueError("late release")
    series = {
        k: [cal[q][1][k] for q in months]
        for k in keys
        if all(k in cal[q][1] for q in months)
    }
    votes = {}
    for k, x in series.items():
        level = prod(x) - 1000**6
        votes[k] = {
            "P": level < 0,
            "B": level > 0,
            "C": prod(x[-3:]) < 1000**3,
            "D": prod(2 * u + 1 for u in x) < 2000**6,
        }
    counts = Counter(a for v in votes.values() for a, c in v.items() if c)
    out = {}
    for k, x in series.items():
        if max(x) >= 1000:
            continue
        arms = "A"
        if len(series) == len(keys):
            arms += "".join(
                a for a in "PBCD" if 2 * (counts[a] - votes[k][a]) > len(keys) - 1
            )
        out[k] = arms
    return out


def replay(g, cal, lag):
    tape = []
    active = {}
    moves = []
    last = {}
    prev = None
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        cut = date.fromisoformat(t)
        if cut.day != 12 or (prev and add_months(prev, 1) != cut.replace(day=1)):
            raise ValueError("misaligned origin")
        prev = cut.replace(day=1)
        voters = {}
        if i >= 19:
            for tag in ("joint", "market16"):
                voters.update(breadth(cal, t, g["groups"][tag]))
        else:
            voters = {k: "A" for k in breadth(cal, t, w["cities"])}
        cells = {}
        for k, c in w["cities"].items():
            j = c["forecast_sign"]["J"]
            live = [(idx, arms) for idx, arms in active.get(k, []) if idx >= i - lag]
            if j > 0 and last.get(k, 0) > 0 and k in voters:
                live.append((i, voters[k]))
            last[k] = j
            active[k] = live
            use = live if j < 0 else []
            flags = "".join(a for a in "PABCD" if any(a in arms for _, arms in use))
            if ("A" in flags) != ("B" in c["flags"]):
                raise ValueError("different alert set")
            cells[k] = update(c, flags)
            if use:
                dates = [g["windows"][idx]["origin"] for idx, _ in use]
                if any(date.fromisoformat(d).replace(day=1) < m for d in dates):
                    raise ValueError("expired alert")
                moves.append({"origin": t, "city": k, "alerts": dates, "flags": flags})
        tape.append({**w, "cities": cells})
    return tape, moves


def score(moves, tape, cal):
    cities = {w["origin"]: w["cities"] for w in tape}
    out = []
    for r in moves:
        t, k = r["origin"], r["city"]
        c = cities[t][k]
        m = date.fromisoformat(t).replace(day=1)
        values = [cal[add_months(m, j)][1][k] for j in range(1, 7)]
        y = prod(values) - 1000**6
        lo = prod(2 * v - 1 for v in values) - 2000**6
        if (y > 0) - (y < 0) != c["observed_sign"]:
            raise ValueError("changed outcome")
        f = c["forecast_pct"]
        diff = abs(c["observed_pct"] - f["A"]) - abs(c["observed_pct"] - f["J"])
        out.append(
            {
                **r,
                "net": c["observed_sign"],
                "lower": (lo > 0) - (lo < 0),
                "error_delta": diff,
            }
        )
    return out


def masks(rows):
    # The indicator for a volume month is shared across issue stages and across
    # every adjacent pair. Never score optimally selected bits as forecasts.
    allowed = []
    for r in rows:
        options = []
        for t in r["alerts"]:
            m = date.fromisoformat(t).replace(day=1)
            options.append((add_months(m, -1), m))
        allowed.append(options)
    keys = sorted({m for options in allowed for pair in options for m in pair})
    if len(keys) > 16:
        raise ValueError("review enumeration size")
    paths = set()
    for bits in product((False, True), repeat=len(keys)):
        chosen = dict(zip(keys, bits, strict=True))
        paths.add(
            tuple(
                i
                for i, options in enumerate(allowed)
                if any(chosen[a] and chosen[b] for a, b in options)
            )
        )
    return paths


def envelope(by_stage, members):
    paths = {(0, 0): 0}
    lower = paths.copy()
    counts = {}
    for k in members:
        rows = [
            {**r, "stage": s} for s in STAGES for r in by_stage[s] if r["city"] == k
        ]
        choices = masks(rows)
        counts[k] = len(choices)

        def combine(previous, key, local=rows, options=choices):
            current = {}
            for p in options:
                a, b = (
                    sum(local[i][key] for i in p if local[i]["stage"] == s)
                    for s in STAGES
                )
                for (u, v), old in previous.items():
                    pair = (a + u, b + v)
                    n = old + len(p)
                    current[pair] = min(current.get(pair, n), n)
            return current

        paths = combine(paths, "net")
        lower = combine(lower, "lower")
    return {
        "masks": counts,
        "nominal": sorted([*p, n] for p, n in paths.items()),
        "lower": sorted([*p, n] for p, n in lower.items()),
    }


def audit(moves, members):
    rows = [r for r in moves if r["city"] in members]
    periods, index = segments(r["origin"] for r in rows if "P" in r["flags"])
    gains = [0] * len(periods)
    for r in rows:
        if "P" in r["flags"]:
            gains[index[r["origin"]]] += r["net"]
    effects = {}
    for a in "PABCD":
        sel = [r for r in rows if a in r["flags"]]
        effects[a] = {
            "n": len(sel),
            **{
                tag: sum(r[tag] for r in sel) for tag in ("net", "lower", "error_delta")
            },
        }
    return {
        "effects": effects,
        "periods": periods,
        "gains": gains,
        "drop": sum(gains) - max([0, *gains]),
    }


def groups(g):
    return {
        "local": list(LOCAL),
        "transfer": [k for k in g["joint"] if k not in LOCAL],
        "market16": g["market16"],
    }
