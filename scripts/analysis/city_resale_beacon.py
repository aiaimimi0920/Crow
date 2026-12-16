"""Test a fixed three-city signal and compare all triplets without selecting one."""

from collections import Counter
from datetime import date
from itertools import combinations
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

LEAD = tuple(sorted(("北京", "广州", "深圳")))
ARMS = "NBDALFR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def predict(f, k, ticks, current, prior):
    n = f["N"]
    s = direction(n)
    out = dict.fromkeys(ARMS, n)
    if not ticks or not s or any(direction(f[a]) != s for a in "UQTDZXN" if a in f):
        return out, 0
    slow = s * (prod(ticks[3:]) - prod(ticks[:3])) < 0
    if k not in LEAD:
        count = sum(current[j] == -s for j in LEAD)
        if count == 3:
            out["D"] = -n / 2
        if slow:
            out["F"] = -n / 2
            if count >= 2:
                out["A"] = -n / 2
            if all(prior[j] == -s for j in LEAD):
                out["L"] = -n / 2
            if count == 3:
                out["B"] = -n / 2
                if s * (ticks[-1] - 1000) < 0:
                    out["R"] = -n / 2
    return out, s if slow else 0


def replay(windows, clock, book, ids, train):
    own, market = book
    rows = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        tape = {k: prices(market, m, k, 2, at) for k in market[m]["ticks"]}
        if len(tape) != 52 or not set(LEAD) <= tape.keys():
            raise ValueError("unmatched signal panel")
        last = {k: direction(v[-1] - 1000) for k, v in tape.items()}
        prior = {k: direction(v[0] - 1000) for k, v in tape.items()}
        cells = {}
        for k, c in w["cities"].items():
            ticks = prices(own, m, k, 6, at) if add_months(m, -5) >= min(own) else None
            p, eligible = predict(c["forecast_pct"], k, ticks, last, prior)
            cells[k] = {**project(c, p), "eligible": eligible, "votes": last}
        rows.append({"origin": t, "cities": cells})
    return rows


def compare(rows):
    first = next(iter(rows[0]["cities"].values()))["votes"]
    totals = dict.fromkeys(combinations(sorted(first), 3), 0)
    for w in rows:
        cs = w["cities"]
        votes = next(iter(cs.values()))["votes"]
        for s in (-1, 1):
            net = {
                k: -s * c["observed_sign"] for k, c in cs.items() if c["eligible"] == s
            }
            if not net:
                continue
            total = sum(net.values())
            keys = sorted(k for k, v in votes.items() if v == -s)
            for trio in combinations(keys, 3):
                a, b, c = trio
                totals[trio] += total - net.get(a, 0) - net.get(b, 0) - net.get(c, 0)
    n = totals[LEAD]
    return {
        "n": len(totals),
        "net": n,
        "below": sum(v < n for v in totals.values()),
        "histogram": dict(Counter(totals.values())),
    }


def audit(rows):
    months = {}
    early = []
    for w in rows:
        cells = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]
        ]
        if cells:
            months[w["origin"][:7]] = paired(cells, "B", "N")
        early.extend(
            c for c in cells if c["forecast_sign"]["N"] == c["forecast_sign"]["R"]
        )
    out = {"early": paired(early, "B", "N"), "months": months}
    if len(rows) == 156 and len(rows[0]["cities"]) in (52, 16):
        out["triplets"] = compare(rows)
        if out["triplets"]["net"] != sum(r["net"] for r in months.values()):
            raise ValueError("unmatched three-city score")
    return out


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "ALFR":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["early"] = g["audit"]["early"]["net"] > 0
    for name, panel in (("joint", g), ("market16", transfer["market16"]["all"])):
        z = panel["audit"]["triplets"]
        checks["rank_" + name] = z["below"] * 100 >= 95 * z["n"]
    return {}
