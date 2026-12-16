"""Local record confirmation for opposite monthly prints in a one-sided market."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import pairwise
from math import prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .city_reversal_metrics import paired

ARMS = "PABCD"


def record(values, sign):
    if len(values) != 13 or sign not in (-1, 1):
        raise ValueError("incomplete record comparison")
    return sign * values[-1] > max(sign, *(sign * x for x in values[:-1]))


def relative(row, city):
    peers = [x for k, x in row.items() if k != city]
    return Fraction(2 * row[city], int(2 * median(peers)))


def triggers(rows, signs):
    if len(rows) != 14 or any(row.keys() != signs.keys() for row in rows):
        raise ValueError("incomplete cohort")
    counts = Counter(signs.values())
    doubles = [{k: prev[k] * now[k] for k in signs} for prev, now in pairwise(rows)]
    picked = {}
    for k, h in signs.items():
        if 2 * counts[h] <= len(signs) or h * (rows[-1][k] - 1000) >= 0:
            continue
        p = record([relative(r, k) for r in doubles], -h)
        a = record([relative(r, k) for r in rows[1:]], -h)
        b = record([Fraction(r[k], 10**6) for r in doubles], -h)
        picked[k] = "".join(
            x for x, on in zip(ARMS, (p, a, b, True, a and p), strict=True) if on
        )
    return picked


def visible(cal, m, issued, pool):
    days = [add_months(m, j) for j in range(-13, 1)]
    if any(cal[q][0] > issued for q in days if q in cal):
        raise ValueError("unpublished feature")
    if any(q not in cal or not set(pool) <= cal[q][1].keys() for q in days):
        return None
    return [{k: cal[q][1][k] for k in pool} for q in days]


def project(w, groups, cal, lag, active, fresh=False):
    months = history(cal, w, lag)
    cities = w["cities"]
    local = {
        k: 100 * (prod(cal[q][1][k] / 10 / 100 for q in reversed(months)) - 1)
        for k in cities
    }
    flags, ready = {}, []
    pools = ("joint", "market16") if active else ("primary",)
    if active:
        for name in pools:
            keys = groups[name]
            rows = visible(cal, months[-1], date.fromisoformat(w["issued_on"]), keys)
            if rows is not None:
                ready.append(name)
                flags.update(triggers(rows, {k: direction(local[k]) for k in keys}))
    cells = {}
    for k, c in cities.items():
        u = local[k]
        arm = flags.get(k, "")
        if fresh:
            if abs(c["forecast_pct"]["U"] - u) > 1e-10:
                raise ValueError("different November anchor")
            result = {**c, "forecast_pct": c["forecast_pct"].copy()}
        else:
            same = c["forecast_sign"]["J"] == direction(u)
            result = update(c, arm if same else "")
        f = result["forecast_pct"]
        f["U"] = u
        f.update({"U" + a: -u / 2 if a in arm else u for a in ARMS})
        s = {a: direction(v) for a, v in f.items()}
        if any(bool(s["U" + a]) != bool(s["U"]) for a in ARMS):
            raise ValueError("lost U coverage")
        cells[k] = {**result, "forecast_sign": s, "local_flags": arm}
    # Truth is used only after every call has been fixed.
    for name in pools:
        keys = groups[name]
        n = Counter(cells[k]["observed_sign"] for k in keys)
        for k in keys:
            c = cells[k]
            c["minority"] = 2 * n[c["observed_sign"]] < len(keys)
    return {**w, "cities": cells, "ready": ready}


def audit(seq, members, base):
    prefix = "U" if base == "U" else ""
    rows = [w["cities"][k] for w in seq for k in members]
    selected = []
    draws: dict[tuple, list] = defaultdict(list)
    ledger = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            s = c["forecast_sign"]
            if not c["local_flags"] or s[base] != s["U"]:
                continue
            gain = -s[base] * c["observed_sign"]
            yes = "P" in c["local_flags"]
            draws[w["origin"], s[base]].append((gain, yes))
            if yes:
                selected.append(c)
                ledger.append(
                    [w["origin"], k, s[base], gain, c["minority"], s.get("J")]
                )
    expected = sum(
        Fraction(sum(v for v, _ in part) * sum(y for _, y in part), len(part))
        for part in draws.values()
    )
    parts = {
        "minority": [c for c in selected if c["minority"]],
        "rest": [c for c in selected if not c["minority"]],
        "up": [c for c in selected if c["forecast_sign"][base] < 0],
        "down": [c for c in selected if c["forecast_sign"][base] > 0],
    }
    for h, name in ((1, "kept"), (-1, "followed"), (0, "flat")):
        parts[name] = [
            c
            for c in selected
            if c["forecast_sign"].get("J", 0) * c["forecast_sign"]["U"] == h
            and "J" in c["forecast_sign"]
        ]
    arm = prefix + "P"
    return {
        "scores": {a: scores(rows, a) for a in [base, arm]},
        "arms": {a: paired(rows, prefix + a, base) for a in ARMS},
        "split": {k: paired(part, arm, base) for k, part in parts.items()},
        "expected": float(expected),
        "ledger": ledger,
    }
