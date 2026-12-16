"""Audit direction fills separately from changes to existing calls."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_era as era
from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_resale_netflat import certain, poll

ARMS = "NBRAMUD"


def fill(n, ticks, market):
    p = dict.fromkeys(ARMS, n)
    if direction(n) or ticks[-3:] != [1000] * 3:
        return p
    if len(ticks) == 6:
        prior = ticks[:3]
        p["B"] = direction(prod(prior) - 10**9) / 10
        p["R"] = next(
            (direction(v - 1000) / 10 for v in reversed(prior) if v != 1000), 0
        )
        p["A"] = -p["R"]
    p.update(M=market / 10, U=0.1, D=-0.1)
    return p


def vote(ticks, keys):
    side = poll([direction(prod(ticks[k][-3:]) - 10**9) for k in keys])
    net = sum(direction(ticks[k][-1] - 1000) for k in keys)
    return side if side * net > 0 else 0


def issue(cal, w, offset):
    base = era.local(cal, w, offset)
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-5, 1)]
    months = [q for q in months if q >= min(cal)]
    if any(str(cal[q][0]) > w["issued_on"] for q in months):
        raise ValueError("unavailable prior print")
    ticks = {k: [cal[q][1][k] for q in months] for k in era.ALL}
    market = vote(ticks, era.PEERS)
    reverse = vote(ticks, era.EXTRA)
    calls = {
        k: fill(n, ticks[k], reverse if k in era.PEERS else market)
        for k, n in base.items()
    }
    return base, calls, ticks


def outcome(cal, w, calls, ticks):
    truth = era.labels(cal, w)
    rows = era.attach(w["origin"], calls, truth)
    t = date.fromisoformat(w["origin"]).replace(day=1)
    for k, c in rows.items():
        y = [cal[add_months(t, i)][1][k] for i in range(1, 7)]
        c.update(robust=certain(y), ticks=ticks[k])
    return rows, truth


def added(c, a):
    p = c["forecast_sign"]
    return not p["N"] and bool(p[a])


def comparison(rows):
    hits = {a: sum(hit(c, a) for c in rows) for a in ARMS}
    return {
        "n": len(rows),
        "hits": hits,
        "edge": hits["B"] - max(hits["U"], hits["D"]),
        "actual": dict(Counter(c["observed_sign"] for c in rows)),
        "side_hits": {
            str(s): sum(c["observed_sign"] == s and hit(c, "B") for c in rows)
            for s in (-1, 1)
        },
    }


def distinct(windows, keys):
    first, separated = [], []
    last_flat, last_kept = {}, {}
    for i, w in enumerate(windows):
        for k in keys:
            c = w[k]
            if c["forecast_sign"]["N"]:
                continue
            if added(c, "B"):
                if last_flat.get(k, -2) != i - 1:
                    first.append(c)
                if i - last_kept.get(k, -6) >= 6:
                    separated.append(c)
                    last_kept[k] = i
            last_flat[k] = i
    return first, separated


def report(windows, keys):
    cells = [w[k] for w in windows for k in keys]
    fixed = [c for c in cells if c["forecast_sign"]["N"]]
    if any(len(set(c["forecast_pct"].values())) != 1 for c in fixed):
        raise ValueError("existing forecast changed")
    scores_by_arm = {a: scores(cells, a) for a in ARMS}
    fills = {}
    for a in ARMS[1:]:
        rows = [c for c in cells if added(c, a)]
        gained = sum(hit(c, a) for c in rows)
        lost = sum(hit(c, "N") for c in rows)
        fills[a] = {
            "n": len(rows),
            "hits": gained,
            "flat_lost": lost,
            "net": gained - lost,
        }
    b = [c for c in cells if added(c, "B")]
    first, separated = distinct(windows, keys)
    matched = comparison(b)
    omit = {
        field: {
            v: comparison([c for c in b if c[field] != v])["edge"]
            for v in sorted({c[field] for c in b})
        }
        for field in ("city", "origin")
    }
    return {
        "n": len(cells),
        "fixed": scores(fixed, "N"),
        "scores": scores_by_arm,
        "fills": fills,
        "matched": matched,
        "first": comparison(first),
        "separated": comparison(separated),
        "robust": comparison([c for c in b if c["robust"]]),
        "omit_edge": omit,
        "diagnostic": matched["edge"] > 0
        and all(min(v.values()) > 0 for v in omit.values())
        and scores_by_arm["B"]["mae_pp"] <= scores_by_arm["N"]["mae_pp"],
    }
