"""Disjoint month-to-date turnover intervals and same-vendor expanding comparisons."""

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_bjratio import pack, trend
from .city_resale_bjshift import consensus
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .city_resale_workflow import counts


def select(reports, t):
    m = add_months(date.fromisoformat(t).replace(day=1), -1)
    pool = sorted(
        [r for r in reports if r["ready"] < t and r["end"][:7] == str(m)[:7]],
        key=lambda r: (r["end"], r["ready"], r["code"]),
    )
    if not pool:
        return []
    final = pool[-1]
    d = date.fromisoformat(final["end"])
    if d.day < 28:
        return []
    candidates = {r["end"]: r for r in pool if r["vendor"] == final["vendor"]}
    seq = []
    for gap in (14, 7, 0):
        k = str(d - timedelta(days=gap))
        if k not in candidates or (seq and candidates[k]["ready"] <= seq[-1]["ready"]):
            return []
        seq.append(candidates[k])
    return seq


def bounds(e, f, early, late):
    if e < 1 or f - e < 1:
        return None
    return [
        [
            Fraction((2 * (f - e) - 2 * s) * early[k], (2 * e + s) * late[k])
            for s in (1, -1)
        ]
        for k in "WCB"
    ]


def periods(seq, t, days, notices):
    start = date.fromisoformat(seq[0]["end"])
    end = date.fromisoformat(seq[-1]["end"])
    at = date.fromisoformat(t)
    a = counts(start.replace(day=1), start, days, notices, at)
    b = counts(start + timedelta(days=1), end, days, notices, at)
    if not a or not b or min(*a.values(), *b.values()) <= 0:
        raise ValueError("unavailable day counts")
    return a, b


def book(origins, reports, permissions, days, notices, loose):
    batches = {}
    previous = defaultdict(list)
    for t in sorted(origins):
        seq = select(reports, t)
        if not seq:
            continue
        codes = [r["code"] for r in seq]
        vendor = seq[-1]["vendor"]
        a, b = periods(seq, t, days, notices)
        shared = set.intersection(*(set(r["cities"]) for r in seq))
        rows = {}
        batches[t] = {
            "codes": codes,
            "days": [a, b],
            "vendor": vendor,
            "common": len(shared),
            "rows": rows,
        }
        for k in sorted(shared):
            if not all(
                arm in permissions[c][k]
                for arm, c in zip("CCC" if loose else "CPP", codes, strict=True)
            ):
                continue
            e = seq[0]["cities"][k][0]
            f = seq[-1]["cities"][k][0]
            ratios = bounds(e, f, a, b)
            if not ratios:
                continue
            hist = previous[k, vendor]
            r = rows[k] = {"ratios": pack(ratios), "history": [q[0] for q in hist]}
            if len(hist) >= 3:
                center = [
                    [median(x[i][j] for _, x in hist) for j in (0, 1)] for i in range(3)
                ]
                votes = [
                    consensus([trend(x, y), trend(x, [1, 1])])
                    for x, y in zip(ratios, center, strict=True)
                ]
                r.update(center=pack(center), signals=[*votes, consensus(votes)])
            hist.append((t, ratios))
    return batches


def replay(g, batches):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        if w["issued_on"] < t:
            raise ValueError("late report cutoff")
        rows = {}
        for k, r in batches.get(t, {}).get("rows", {}).items():
            if "signals" not in r:
                continue
            h = w["cities"][k]["forecast_sign"]["A"]
            rows[k] = {
                "actions": "".join(
                    a for a, s in zip("PBCD", r["signals"], strict=True) if h * s < 0
                )
            }
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape
