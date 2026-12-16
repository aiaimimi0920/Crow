"""Learn the historical value of overruling a prediction, not the majority label."""

from collections import Counter
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from . import city_resale_macroanalog as analog
from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_pipeline import change
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def membership(ids, train):
    return {
        g: {k for k, h in ids.items() if h in train and h != g}
        for g in set(ids.values())
    }


def evidence(cells, pool, side, matched):
    return [
        c
        for k, c in cells.items()
        if k in pool
        and c["forecast_sign"]["B"] == side
        and (not matched or c["moving"])
    ]


def effect(cs):
    net = 0
    delta = []
    for c in cs:
        d = c["forecast_pct"]["B"]
        net -= c["forecast_sign"]["B"] * c["observed_sign"]
        y = c["observed_pct"]
        delta.append(abs(-d / 2 - y) - abs(d - y))
    return net, fsum(delta)


def distances(history, now):
    if now is None or len(history) < 36:
        return {}
    cols = []
    for col in zip(*history.values(), now, strict=True):
        rank = analog.midrank(col)
        cols.append([abs(v - rank[-1]) for v in rank[:-1]])
    return {
        u: (sum(vals), sum(vals[:3]), sum(vals[:6]))
        for u, vals in zip(history, zip(*cols, strict=True), strict=True)
    }


def assess(dist, previous, pool, side, refs):
    rows = {t: evidence(previous[t], pool, side, True) for t in dist}
    broad = {t: evidence(previous[t], pool, side, False) for t in dist}
    selected = {}
    approved = []
    for a, col in (("B", 0), ("C", 1), ("Y", 2), ("P", 0), ("H", None)):
        batch = broad if a == "P" else rows
        rank = [
            (v[col] if col is not None else -date.fromisoformat(t).toordinal(), t)
            for t, v in dist.items()
            if len(batch[t]) >= 3
        ]
        chosen = analog.choose(rank)
        selected[a] = chosen
        if not chosen:
            continue
        scores = [effect(batch[t]) for t in chosen]
        if all(n > 0 for n, _ in scores):
            if a == "B":
                approved.append("A")
            if all(change <= 0 for _, change in scores):
                approved.append(a)
    counts = [len(rows[u]) for u in refs]
    if not counts or min(counts) < 3:
        support = "insufficient"
    elif all(effect(rows[u])[0] > 0 for u in refs):
        support = "supported"
    else:
        support = "not_unanimous"
    return {
        "selected": selected,
        "approved": approved,
        "counts": counts,
        "support": support,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, peers, records) = book
    cal = pair[0]
    pools = membership(ids, train)
    if peers[min(peers)]["ticks"].keys() & ids.keys() or cal.keys() != peers.keys():
        raise ValueError("invalid external market")
    old = trend.replay(windows, clock, (data, pair), ids, train)
    calls = analog.forecast(peers, clock, [w["origin"] for w in old], records)
    records_by_t = {}
    previous = {}
    out = []
    for w in old:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        now = analog.features(peers, info, latest(records, t, at))
        history = {
            u: v for u, v in records_by_t.items() if analog.eligible(clock[u], info)
        }
        dist = distances(history, now)
        cache = {}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            s = c["forecast_sign"]["B"]
            moving = bool(
                s and add_months(m, -3) >= min(cal) and change(cal, m, k, at) == -s
            )
            detail = None
            if moving and dist:
                group = ids[k]
                if (group, s) not in cache:
                    cache[group, s] = assess(
                        dist, previous, pools[group], s, calls[t]["neighbors"]["B"]
                    )
                detail = cache[group, s]
                p.update({a: -d / 2 for a in detail["approved"]})
                if calls[t]["votes"]["B"] == -s:
                    p["R"] = -d / 2
            c["moving"] = moving
            cells[k] = {**project(c, p), "year_end": str(m)[:7], "case": detail}
        previous[t] = w["cities"]
        if now is not None:
            records_by_t[t] = now
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    result = yearly.audit(rows)
    totals = Counter()
    logs = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            detail = c.get("case")
            if not detail:
                continue
            totals["eligible"] += 1
            if detail["selected"]["B"]:
                totals["matched"] += 1
            p = c["forecast_sign"]
            if p["R"] != p["D"]:
                totals[detail["support"]] += 1
            if p["R"] != p["D"] or p["B"] != p["D"]:
                logs.append(
                    [
                        t,
                        k,
                        detail["counts"],
                        detail["selected"]["B"],
                        detail["approved"],
                    ]
                )
    return {**result, "totals": dict(totals), "logs": logs}


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        for arm in "CR":
            diff = a["pairs"]["B-" + arm]
            checks[name + "_vs_" + arm] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
    return {}
