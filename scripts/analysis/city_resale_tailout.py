"""Bullish dissent outside recent tail events. Overlap is removed only at scoring."""

from collections import Counter
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import scores
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailfade import events, panel
from .city_resale_tailturn import POOLS, summarize
from .city_resale_tailvote import poll
from .city_resale_yearmean import update


def direction_bound(ticks, h):
    return h * (prod(2 * x - h for x in ticks) - 2000 ** len(ticks)) > 0


def decision(k, pools, signs, years, rising):
    votes = [poll(s, signs, k, -1) for s in pools]
    if any(2 * x <= n for x, n in votes):
        return None
    counts = [len((s - {k}) & years) for s in pools] if years is not None else []
    aligned = bool(counts) and all(
        2 * x > n for x, (_, n) in zip(counts, votes, strict=True)
    )
    strong = all(4 * x > 3 * n for x, n in votes)
    local = years is not None and k in years
    flags = "B"
    if aligned:
        flags = "PB" + ("C" if strong else "") + ("D" if local and rising else "")
    return {
        "votes": votes,
        "years": counts,
        "rising": rising,
        "local_down": local,
        "actions": flags,
    }


def plans(w, cal, m, pools, cache):
    keys = set.union(*pools)
    if w["cities"].keys() != keys:
        raise ValueError("unbalanced voting panel")
    data = panel(cal, m, 8, keys)
    if not data:
        return {}, "incomplete"
    excluded = set()
    for j in range(3):
        q = add_months(m, -j)
        if q not in cache:
            cache[q] = set(events(cal, q, pools))
        excluded.update(cache[q])
    annual = panel(cal, add_months(m, -3), 12, keys)
    years = (
        None if not annual else {k for k, v in annual.items() if direction_bound(v, -1)}
    )
    signs = {k: c["forecast_sign"]["J"] for k, c in w["cities"].items()}
    result = {}
    for k, c in w["cities"].items():
        f = c["forecast_pct"]
        if k not in excluded and f["A"] == f["J"] > 0:
            result[k] = decision(
                k, pools, signs, years, direction_bound(data[k][-3:], 1)
            )
    return result, "complete" if annual else "no_year"


def replay(g, cal, lag):
    pools = [set(g["groups"][k]) for k in POOLS]
    cache, tape = {}, []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        selected, state = plans(w, cal, m, pools, cache) if i >= 19 else ({}, "early")
        cells = {}
        for k, c in w["cities"].items():
            info = selected.get(k)
            f = c["forecast_pct"]
            flags = "PABCD" if f["A"] != f["J"] else ""
            if info:
                flags = info["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("different A")
            cells[k] = dict(r, tailout=info)
        tape.append({**w, "cities": cells, "tailout_state": state})
    return tape


def period(origin):
    t = date.fromisoformat(origin).replace(day=1)
    if add_months(t, 6) < date(2023, 6, 1):
        return "before"
    if add_months(t, 1) > date(2024, 2, 1):
        return "after"
    return "overlap"


def ceiling(groups):
    """Include all ties at once. The empty prefix has zero net in every group."""
    bins = []
    for rows in groups:
        group: Counter[Fraction] = Counter()
        for r in rows:
            if "P" in r["actions"] and period(r["origin"]) != "overlap":
                group[min(Fraction(*v) for v in r["votes"])] += r["net"]
        bins.append(group)
    levels = sorted(set().union(*bins), reverse=True)
    totals = [0] * len(bins)
    best = 0
    for level in levels:
        totals = [s + group[level] for s, group in zip(totals, bins, strict=True)]
        best = max(best, min(totals))
    return {"levels": len(levels), "best_min_net": best}


def sample(seq, members, rows):
    cells = [w["cities"][k] for w in seq for k in members]
    out = {
        "n": len(cells),
        "months": len(seq),
        "scores": {a: scores(cells, a) for a in "JAPBCD"},
        **{a: summarize(rows, a) for a in "PBCD"},
    }
    for a in "PBCD":
        p, b = (out["scores"][k] for k in (a, "A"))
        if (
            p["hits"] - b["hits"] != out[a]["net"]
            or p["directional_n"] != b["directional_n"]
        ):
            raise ValueError("unmatched holdback scores")
    return out


def audit(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            z = c["tailout"]
            if not z:
                continue
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            f, y = c["forecast_pct"]["A"], c["observed_pct"]
            rows.append(
                {
                    **z,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "city": k,
                    "h": 1,
                    "net": -c["observed_sign"],
                    "adverse": adverse(ticks, 1),
                    "delta": abs(-f / 2 - y) - abs(f - y),
                }
            )
    out = {
        "states": dict(Counter(w["tailout_state"] for w in seq)),
        "ledger": rows,
        "post_hoc": ceiling([rows]),
        **{a: summarize(rows, a) for a in "PBCD"},
    }
    for name in ("before", "after", "clean", "overlap"):

        def keep(r, key=name):
            part = period(r["origin"])
            return part != "overlap" if key == "clean" else part == key

        out[name] = sample(
            [w for w in seq if keep(w)], members, [r for r in rows if keep(r)]
        )
    if out["clean"]["n"] + out["overlap"]["n"] != len(seq) * len(members):
        raise ValueError("missing origins")
    return out
