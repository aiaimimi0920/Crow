"""Direct reconstruction and a closure min-cut independent of the matching algorithm."""

from collections import Counter, defaultdict
from fractions import Fraction

import pytest

from tests.analysis.test_city_resale_broker_replay import (
    FIRST,
    REST,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sheet,
    sign,
    verify_stats,
    votes,
)
from tests.analysis.test_city_resale_broker_replay import LAST as PARENT
from tests.analysis.test_city_resale_broker_replay import SHA as PARENT_SHA

LAST = "city-resale-brokerlead-20261216-v1.json"
SHA = "6d1e6692344b3b790acd60b4ce93737e1bc8b4e07da0c596a0e41b5f01aa7ad7"


def stronger(a, b):
    return a["h"] == b["h"] and all(a[k] <= b[k] for k in ("own", "last", "relative"))


def closure(rows):
    # Buying a point forces all stronger points into the same source-side cut.
    capacity = defaultdict(Counter)
    n = len(rows)
    supply = 0
    for i, r in enumerate(rows):
        if r["net"] > 0:
            capacity[-1][i] = 1
            supply += 1
        elif r["net"] < 0:
            capacity[i][-2] = 1
        for j, q in enumerate(rows):
            if i != j and stronger(r, q):
                capacity[i][j] = n + 1
    while True:
        prev = {-1: None}
        todo = [-1]
        while todo and -2 not in prev:
            u = todo.pop()
            for v, space in capacity[u].items():
                if space and v not in prev:
                    prev[v] = u
                    todo.append(v)
        if -2 not in prev:
            return supply
        node = -2
        while node != -1:
            parent = prev[node]
            capacity[parent][node] -= 1
            capacity[node][parent] += 1
            node = parent
        supply -= 1


def optimality(g, z, all_rows):
    bins = {k: set(g["groups"][k]) for k in ("primary", "other48", "market16")}
    bins.update(leaders=FIRST, beijing={"北京"}, others=FIRST - {"北京"}, rest=REST)
    for k, names in bins.items():
        rows = [r for r in all_rows if r["city"] in names]
        a = z["oracle_only"][k]
        assert a["rows"] == rows
        assert a["net"] == sum(r["net"] for r in rows)
        assert a["without_2019"] == sum(
            r["net"] for r in rows if not r["t"].startswith("2019")
        )
        assert a["errors"] == sum(r["net"] > 0 for r in rows)
        p = a["proof"]
        used = set()
        for i, j in p["pairs"]:
            assert i not in used and j not in used
            assert rows[i]["net"] == 1 and rows[j]["net"] == -1
            assert stronger(rows[i], rows[j])
            used.update([i, j])
        chosen = set(p["selected"])
        assert len(chosen) == len(p["selected"])
        assert (
            sum(rows[i]["net"] for i in chosen)
            == p["max_net"]
            == a["errors"] - len(p["pairs"])
        )
        assert all(
            j in chosen or not stronger(rows[i], r)
            for i in chosen
            for j, r in enumerate(rows)
        )
        if k not in ("other48", "market16"):
            assert closure(rows) == p["max_net"]


def rebuild(g, z, prices, labels, calendar, equities, delay):
    moves, all_rows = {}, []
    for w in g["windows"]:
        t = w["origin"]
        info = votes(calendar, equities, w["issued_on"], delay)
        if not info:
            continue
        rel = sum(info["relative"])
        own = sum(info["own"])
        for k, c in sorted(w["cities"].items()):
            h = sign(c["forecast_pct"]["A"])
            if rel * h >= 0 or h * (prices[ix(w["reference_month"])][k] - 1000) < 0:
                continue
            flags = ""
            if k in FIRST:
                flags = "B" if own * h >= 0 else "PBC"
            elif own * h < 0:
                flags = "C" if k in REST else "D"
            if flags:
                r = {
                    "actions": flags,
                    "own": -own * h,
                    "relative": -rel * h,
                    "last": -h * info["relative"][2],
                }
                moves.setdefault(t, {})[k] = r
                if own * h < 0:
                    all_rows.append(
                        {**r, "h": h, "city": k, "net": -h * sign(labels[t, k]), "t": t}
                    )
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    optimality(g, z, all_rows)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_brokerlead():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    calendar = sheet(doc, "CITYBANK")["days"]
    data = sheet(doc, "BROKER")
    equities = [
        {d: Fraction(c, o) for d, (o, c) in data[s]["cents"].items()}
        for s in ("sz000560", "sz002285")
    ]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for delay, z in ((0, current), (7, current["delay"])):
            rebuild(g, z, prices, labels, calendar, equities, delay)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
