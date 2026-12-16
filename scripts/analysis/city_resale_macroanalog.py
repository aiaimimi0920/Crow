"""Cross-market analogues with purged history and a deterministic rank metric."""

from collections import Counter
from datetime import date
from math import prod

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_pipeline import FIELDS, change, extra_checks
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay")
COLUMNS = {
    "B": slice(0, 9),
    "A": slice(0, 6),
    "C": slice(0, 3),
    "Y": slice(3, 6),
    "P": slice(3, 9),
}


def sign(x):
    return int(x > 0) - int(x < 0)


def features(peers, w, r):
    if not r:
        return None
    macro = [r[k + "_yoy_tenths"] for k in ("residential", "deposit", "mortgage")]
    macro.extend(r["residential_supply"][k][1] for k in FIELDS)
    if None in macro:
        return None
    m = date.fromisoformat(w["reference_month"] + "-01")
    a = b = c = 0
    for k, ticks in peers[m]["ticks"].items():
        seq = prices(peers, m, k, 3, w["issued_on"])
        a += sign(seq[-1] - 1000)
        b += sign(prod(seq) - 10**9)
        c += sign(ticks[1] - 1000)
    return [a, b, c, *macro]


def eligible(old, w):
    return (
        old["target_month"] < w["reference_month"]
        and old["label_ready"] < w["issued_on"]
    )


def midrank(column):
    prior = 0
    pos = {}
    for v, n in sorted(Counter(column).items()):
        pos[v] = 2 * prior + n + 1
        prior += n
    return [pos[v] for v in column]


def choose(distances):
    chosen = []
    for _, t in sorted(distances):
        m = date.fromisoformat(t)
        if all(abs((m.year - d.year) * 12 + m.month - d.month) >= 12 for d in chosen):
            chosen.append(m)
            if len(chosen) == 3:
                return list(map(str, chosen))
    return []


def matches(history, now):
    if now is None or len(history) < 36:
        return {k: [] for k in COLUMNS}
    delta = []
    for column in zip(*history.values(), now, strict=True):
        scores = midrank(column)
        delta.append([abs(v - scores[-1]) for v in scores[:-1]])
    return {
        k: choose(
            [
                (sum(diff), t)
                for t, diff in zip(history, zip(*delta[sl], strict=True), strict=True)
            ]
        )
        for k, sl in COLUMNS.items()
    }


def truth(peers, w):
    end = date.fromisoformat(w["target_month"] + "-01")
    if peers[end]["public_by_day"] != w["label_ready"]:
        raise ValueError("unmatched label date")
    counts = Counter(
        sign(prod(prices(peers, end, k, 6, w["label_ready"])) - 10**18)
        for k in peers[end]["ticks"]
    )
    strong = next((v for v in (-1, 1) if 3 * counts[v] >= 2 * counts.total()), 0)
    return strong, sign(counts[1] - counts[-1])


def forecast(peers, clock, origins, records):
    history = {}
    labels = {}
    result = {}
    for t in origins:
        w = clock[t]
        r = latest(records, t, w["issued_on"])
        current = features(peers, w, r)
        mature = {u: x for u, x in history.items() if eligible(clock[u], w)}
        neighbors = matches(mature, current)
        votes = {}
        for arm, months in neighbors.items():
            for u in months:
                if u not in labels:
                    labels[u] = truth(peers, clock[u])[0]
            values = [labels[u] for u in months]
            votes[arm] = next((s for s in (-1, 1) if values.count(s) == 3), 0)
            if arm == "B":
                votes["R"] = next((s for s in (-1, 1) if values.count(s) >= 2), 0)
        result[t] = {
            "history": len(mature),
            "report": r["observation_month"] if r else None,
            "neighbors": neighbors,
            "votes": votes,
        }
        if current is not None:
            history[t] = current
    return result


def replay(windows, clock, book, ids, train):
    data, (pair, peers, records) = book
    if peers[min(peers)]["ticks"].keys() & ids.keys() or pair[0].keys() != peers.keys():
        raise ValueError("invalid external market")
    old = trend.replay(windows, clock, (data, pair), ids, train)
    forecasts = forecast(peers, clock, [w["origin"] for w in old], records)
    out = []
    for w in old:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        votes = forecasts[t]["votes"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            s = -c["forecast_sign"]["B"]
            if s and s in votes.values():
                if votes["B"] == s:
                    p["H"] = -d / 2
                if change(pair[0], m, k, info["issued_on"]) == s:
                    p.update({a: -d / 2 for a, v in votes.items() if v == s})
            cells[k] = {**project(c, p), "year_end": str(m)[:7], "analog": forecasts[t]}
        out.append({"origin": t, "cities": cells})
    for t, call in forecasts.items():
        call["actual"] = truth(peers, clock[t])[1]
    return out


def audit(rows):
    result = yearly.audit(rows)
    calls = {
        w["origin"]: next(iter(w["cities"].values()))["analog"]
        for w in rows
        if w["origin"] >= "2013-05-01"
    }
    market = {}
    for a in (*COLUMNS, "R"):
        eligible = [v for v in calls.values() if v["votes"][a]]
        market[a] = {
            "n": len(eligible),
            "hits": sum(v["actual"] == v["votes"][a] for v in eligible),
        }
    return {**result, "calls": calls, "market": market}
