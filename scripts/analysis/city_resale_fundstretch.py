"""Separate funding strain from loss of breadth, excluding the subject city."""

from collections import Counter

from .city_resale_flatfill import history
from .city_resale_landproxy import split
from .city_resale_yearmean import update
from .city_resale_zonebuild import safe
from .run_city_buyer_funds import latest


def gap(x):
    loan, own, starts, sales = x

    def side(v):
        return int(v > max(starts, sales) + 1) - int(v < min(starts, sales) - 1)

    a, b = side(loan), side(own)
    return (a if a == b else 0, a, b)


def balances(members, rows):
    values = [{k: safe(row[k] - 1000) for k in members} for row in rows]
    totals = [sum(t.values()) for t in values]
    return {k: [n - t[k] for n, t in zip(totals, values, strict=True)] for k in members}


def flags(j, ticks, net, votes):
    if not j or votes is None:
        return ""
    a, b, c = ticks
    local = safe(2 * c - a - b, 2) == -j
    prior, now = net
    turn = j * prior > j * now > 0
    full, loan, own = (q == -j for q in votes)
    yes = (
        full and turn and local,
        full and local,
        turn and local,
        turn and loan and local,
        turn and own and local,
        full,
        turn,
    )
    return "".join(a for a, ok in zip("PABCDVW", yes, strict=True) if ok)


def replay(g, cal, lag, series):
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        r = latest(series, w["origin"], w["issued_on"])
        m = r["observation_month"] if r else None
        if w["plans"]["report"] != m:
            raise ValueError("different release clock")
        votes = gap(r["x"]) if i >= 19 and r and r["x"] is not None else None
        peers = {}
        if votes is not None:
            rows = [cal[d][1] for d in months[1:]]
            for tag in ("joint", "market16"):
                peers.update(balances(g["groups"][tag], rows))
            if peers.keys() != w["cities"].keys():
                raise ValueError("incomplete peer groups")
        cells = {}
        for k, c in w["cities"].items():
            ticks = [cal[d][1][k] for d in months]
            actions = flags(c["forecast_sign"]["J"], ticks, peers.get(k), votes)
            cells[k] = {**update(c, actions), "peers": peers.get(k)}
        tape.append({**w, "plans": {"report": m, "votes": votes}, "cities": cells})
    return tape


def audit(seq, keys):
    parts = split(seq, keys)
    net: Counter[str] = Counter()
    residual = 0
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            if "P" in c["flags"]:
                gain = -c["observed_sign"] * c["forecast_sign"]["J"]
                net[w["plans"]["report"]] += gain
                if w["origin"][:4] not in ("2021", "2024"):
                    residual += gain
    parts["by_release"] = dict(net)
    parts["drop_known"] = residual
    parts["drop_best"] = sum(net.values()) - max(net.values(), default=0)
    return parts


def stronger(z, info):
    h = z["all"]["scores"]
    return info["drop_known"] > 0 and all(h["P"]["hits"] > h[a]["hits"] for a in "AB")
