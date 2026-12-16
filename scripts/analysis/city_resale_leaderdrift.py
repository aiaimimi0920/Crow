"""Distinguish annual leadership from a simultaneous local price decline."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_leaderbase import bounds, edge
from .city_reversal_metrics import paired

ARMS = "LPRFSMQVH"
PAIRS = tuple(a + "-B" for a in ARMS) + tuple("P-" + a for a in "NJKLRFSMQ")


def falling(xs, n=3, half=1):
    if len(xs) < n:
        raise ValueError("short price history")
    return prod(2 * v + half for v in xs[-n:]) < 2000**n


def decisions(history):
    r, f = [falling(xs) for xs in history]
    veto = {
        "L": False,
        "P": r and f,
        "R": r,
        "F": f,
        "S": r or f,
        "M": all(falling(xs, 1) for xs in history),
        "Q": all(falling(xs, 6) for xs in history),
        "V": all(falling(xs, 3, 0) for xs in history),
    }
    return "".join(k for k, v in veto.items() if not v)


def comparable(pair, m, k, issued):
    if add_months(m, -11) < min(pair[0]):
        return False
    result = []
    for cal in pair:
        ticks = prices(cal, m, k, 12, issued)
        result.append(bounds(cal[m]["ticks"][k][1], ticks, 1, False))
    annual, new = (cal[m]["ticks"][k][1] for cal in pair)
    y, _, d, _ = edge(result)
    return annual > 1000 and annual - new > 1 and y > 1 and d > 0


def replay(rows, pair):
    out, tape, others = [], [], []
    for w in rows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = w["issued_on"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["B"]
            p = dict.fromkeys(ARMS, b)
            if b < 0 and comparable(pair, m, k, at):
                history = [prices(cal, m, k, 6, at) for cal in pair]
                flags = decisions(history)
                item = {
                    "city": k,
                    "origin": w["origin"],
                    "truth": c["observed_sign"],
                    "history": history,
                    "flags": flags,
                }
                if f["L"] != b:
                    p.update(dict.fromkeys(flags, -b / 2))
                    p["H"] = p["P"] if "P" in flags else b / 2
                    tape.append(item)
                else:
                    others.append(item)
            if p["L"] != f["L"]:
                raise ValueError("unmatched annual lead")
            cells[k] = project(c, {**p, **{a: f[a] for a in "BNJK"}})
        out.append({**w, "cities": cells})
    return out, tape, others


def matched(others):
    groups = defaultdict(lambda: ([], []))
    for e in others:
        groups[e["origin"]]["P" in e["flags"]].append(e)
    detail = []
    cities = [set(), set()]
    n = [0, 0]
    down = [0, 0]
    expected = Fraction()
    for t, arms in sorted(groups.items()):
        if not all(arms):
            continue
        counts = [len(a) for a in arms]
        falls = [sum(e["truth"] < 0 for e in a) for a in arms]
        expected += Fraction(counts[0] * falls[1], counts[1])
        for j, arm in enumerate(arms):
            cities[j].update(e["city"] for e in arm)
            n[j] += counts[j]
            down[j] += falls[j]
        detail.append({"origin": t, "n": counts, "down": falls})
    return {
        "eligible": len(others),
        "months": len(detail),
        "cities": [len(v) for v in cities],
        "n": n,
        "down": down,
        "detail": detail,
        "delta_pp": float(100 * (down[0] - expected) / n[0]) if n[0] else None,
    }


def without_haikou(seq):
    cells = [c for w in seq for k, c in w["cities"].items() if k != "海口"]
    return paired(cells, "P", "L")
