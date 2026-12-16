"""Bound the lifetime of direct demand alerts by their first target release."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadwave import segments
from .city_resale_yearmean import update

LOCAL = ("北京", "深圳")


def support(rows, windows):
    by = {w["origin"]: w["cities"] for w in windows}
    marks = {}
    for origin, k, off, on, _, channels in rows:
        bit = channels.get("joint", {}).get(k)
        key = (origin, k)
        if (
            key in marks
            or k not in LOCAL
            or bit not in ("V", "C", "VC")
            or not off < 0 < on
            or by[origin][k]["forecast_pct"]["J"] != on
        ):
            raise ValueError("unmatched direct support")
        marks[key] = bit
    return marks


def decide(trail, m):
    for i in range(len(trail) - 1, -1, -1):
        row = trail[i]
        if row["month"] < m or not row["sign"]:
            return "", None
        if row["sign"] < 0:
            continue
        prev = trail[i - 1] if i > 0 else None
        a = row["mark"]
        b = prev["mark"] if prev else ""
        twice = bool(a and b)
        rare = bool(prev and row["rare"] and prev["rare"] and prev["sign"] > 0)
        tests = (twice, bool(a), "V" in a and "V" in b, "C" in a and "C" in b, rare)
        actions = "".join(k for k, t in zip("PABCD", tests, strict=True) if t)
        return actions, [str(row["month"])[:7], b, a] if actions else None
    return "", None


def replay(g, cal, lag, rows):
    marks = support(rows, g["windows"])
    pools = [g["groups"][a] for a in ("joint", "market16")]
    trails: dict[str, list] = {}
    tape = []
    previous = None
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if previous is not None and t != add_months(previous, 1):
            raise ValueError("non-consecutive origin")
        previous = t
        rare = {}
        if i >= 19:
            for keys in pools:
                n = sum(w["cities"][k]["forecast_sign"]["J"] > 0 for k in keys)
                rare.update(dict.fromkeys(keys, 4 * n <= len(keys)))
        cells = {}
        for k, c in w["cities"].items():
            actions, end = "", None
            if i >= 19:
                trail = trails.setdefault(k, [])
                sign = c["forecast_sign"]["J"]
                if sign < 0:
                    actions, end = decide(trail, m)
                trail.append(
                    {
                        "month": t,
                        "sign": sign,
                        "rare": rare[k],
                        "mark": marks.pop((w["origin"], k), ""),
                    }
                )
            cells[k] = {**update(c, actions), "bridge": end}
        tape.append({**w, "cities": cells})
    if marks:
        raise ValueError("unused demand event")
    return tape


def audit(seq, members, cal):
    ledger = []
    by_end: Counter = Counter()
    counts: Counter = Counter()
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            y = c["observed_sign"]
            for a in c["flags"]:
                for tag, n in (("last58", 58), ("last34", 34), ("before2026", 0)):
                    if i >= len(seq) - n if n else w["origin"][:4] < "2026":
                        counts[a + "_" + tag] += y
                        counts[a + "_" + tag + "_n"] += 1
            if "P" not in c["flags"]:
                continue
            t = date.fromisoformat(w["origin"]).replace(day=1)
            lo = (
                prod(2 * cal[add_months(t, j)][1][k] - 1 for j in range(1, 7)) - 2000**6
            )
            adverse = int(lo > 0) - int(lo < 0)
            end, b, a = c["bridge"]
            by_end[end] += y
            counts.update(net=y, adverse=adverse)
            counts[k] += y
            ledger.append(
                [
                    w["origin"],
                    k,
                    end,
                    b,
                    a,
                    y,
                    adverse,
                    c["observed_pct"],
                    c["forecast_pct"]["J"],
                ]
            )
    intervals, index = segments(r[0] for r in ledger)
    gains = [0] * len(intervals)
    for r in ledger:
        gains[index[r[0]]] += r[5]
    return {
        "ledger": ledger,
        "counts": counts,
        "by_end": by_end,
        "intervals": intervals,
        "gains": gains,
        "drop": sum(gains) - max([0, *gains]),
    }
