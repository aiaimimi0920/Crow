"""Independently enumerate two-fold pairs, tie weights and complete forecast arrays."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_synthsize_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthsize_replay import MIRROR, SPAN, outside
from tests.analysis.test_city_resale_synthsize_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthfold-20261216-v1.json"
SHA = "e7f72a5b1b0a6b26f6a73acd5310005e07ddc2dfe8228739f2b74b847c3265ec"


def partitions(peers):
    orders = [sorted(peers)]
    for i in range(48):
        orders.append(
            [
                j
                for _, j in sorted(
                    (sha256((str(i) + ":" + j).encode("utf8")).hexdigest(), j)
                    for j in peers
                )
            ]
        )
    return [[set(v[i::3]) for i in range(3)] for v in orders]


def verify_votes(r, peers, panels, fs, prices):
    s, t, k = r["stage"], r["origin"], r["city"]
    m = ix(r["month"])

    def growth(j, shift):
        return (
            prod(
                (Decimal(int(prices[u][j])) + Decimal(shift) / 2) / 1000
                for u in range(m - 2, m + 1)
            )
            * 100
            - 100
        )

    gains = {j: growth(j, 1) for j in peers}
    own = growth(k, -1)
    rs = {j: round(Decimal(str(fs[s, t, j]["R"])), 12) for j in peers}
    costs = {
        j: sum((prices[u][j] - prices[u][k]) ** 2 for u in range(m - 38, m - 2))
        for j in peers
    }

    def valid(pool):
        assert k not in pool and len(pool) == 16
        cut = sorted(costs[j] for j in pool)[5]
        tied = [j for j in pool if costs[j] == cut]
        fixed = [j for j in pool if costs[j] < cut]

        def total(x):
            return len(tied) * sum(x[j] for j in fixed) + (6 - len(fixed)) * sum(
                x[j] for j in tied
            )

        if total(rs) < 0 and total(rs) + 6 * len(tied) * own > total(gains):
            return dict.fromkeys(fixed, Fraction(1, 6)) | dict.fromkeys(
                tied, Fraction(6 - len(fixed), 6 * len(tied))
            )
        return {}

    votes = []
    unanimous = []
    weights = defaultdict(Fraction)
    for i, p in enumerate(panels):
        baskets = [valid(group) for group in p if k not in group]
        good = [bool(z) for z in baskets]
        assert r["counts"][i] == sum(good)
        if i:
            votes.extend(a and b for a, b in combinations(good, 2))
            if "P" in r["actions"]:
                for left, right in combinations(baskets, 2):
                    if left and right:
                        assert left.keys().isdisjoint(right)
                        for j, weight in (left | right).items():
                            weights[j] += weight / 2
            unanimous.append(all(good))
        else:
            original = all(good)
    assert len(r["counts"]) == 49
    assert (r["yes"], r["total"], r["full"]) == (sum(votes), len(votes), sum(unanimous))
    flags = (
        ("P" if votes.count(True) > votes.count(False) else "")
        + ("B" if original else "")
        + ("C" if sum(unanimous) > 24 else "")
        + ("D" if original else "")
    )
    assert flags == r["mask"]
    assert r["actions"] == ("" if r["overlap"] else flags)
    if "P" in r["actions"]:
        assert sum(weights.values()) == sum(votes) and k not in weights
        return {j: w / sum(votes) for j, w in weights.items()}
    return None


def explain(r, weights, fs, prices, truth):
    """Post-settlement only: split the error of the supporting baskets, not the capped call."""
    s, t, k = r["stage"], r["origin"], r["city"]
    m, end = ix(r["month"]), ix(t)

    def avg(fn):
        return fsum(w * fn(j) for j, w in weights.items())

    def spread(start, stop):
        def gain(j):
            return 100 * (prod(prices[u][j] / 1000 for u in range(start, stop + 1)) - 1)

        return gain(k) - avg(gain)

    market = avg(lambda j: float(round(Decimal(str(fs[s, t, j]["R"])), 12)))
    expected = spread(m - 2, m)
    realized = avg(lambda j: truth[t, j])
    y = truth[t, k]
    gap = spread(end + 1, end + 6)
    assert gap == pytest.approx(y - realized, abs=1e-10)
    assert market < 0 < market + expected
    assert market + expected - y == pytest.approx(
        market - realized + expected - gap, abs=1e-10
    )
    print(
        s,
        t[:7],
        k,
        "y M x U gap bridge first last U+x M+gap",
        *(
            round(v, 4)
            for v in (
                y,
                market,
                expected,
                realized,
                gap,
                spread(m + 1, end),
                spread(end + 1, end + 3),
                spread(end + 4, end + 6),
                realized + expected,
                market + gap,
            )
        ),
    )


def check_scores(q, cells, values, truth, rows):
    assert q["n"] == len(cells)
    for a, v in q["scores"].items():
        assert v["coverage"] == sum(bool(sign(values[j][a])) for j in cells)
        assert v["hits"] == sum(sign(values[j][a]) == sign(truth[j]) for j in cells)
        assert v["mae"] == pytest.approx(
            fsum(abs(values[j][a] - truth[j]) for j in cells) / len(cells), abs=1e-10
        )
        if a not in "PBCD":
            continue
        active = {j: rows[j] for j in cells if j in rows and a in rows[j]["actions"]}
        for name, mae in q["alternatives"][a].items():

            def alt(j, name=name, active=active, a=a):
                if j not in active:
                    return values[j]["cap"]
                return {
                    "half": -values[j][a],
                    "reverse": -values[j]["cap"],
                    "raw": -values[j]["R"] / 2,
                }[name]

            assert mae == pytest.approx(
                fsum(abs(alt(j) - truth[j]) for j in cells) / len(cells), abs=1e-10
            )
        if "audit" in q:
            z = q["audit"][a]
            net = {j: r["net"] for j, r in active.items()}
            assert z["n"] == len(net) and z["net"] == sum(net.values())
            assert z["adverse"] == sum(r["adverse"] for r in active.values())
            assert z["early"] == sum(
                v for (t, k), v in net.items() if ix(t) <= ix(cells[-1][0]) - 5
            )
            assert z["drop_city"] == min(
                [z["net"]]
                + [sum(v for (_, k), v in net.items() if k != city) for _, city in net]
            )
            assert z["drop_six"] == min(
                [z["net"]]
                + [
                    sum(v for (t, _), v in net.items() if not u <= ix(t) < u + 6)
                    for u in range(ix(cells[0][0]) - 5, ix(cells[-1][0]) + 1)
                ]
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthfold():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prev, span, mirror = map(read, (PARENT, SPAN, MIRROR))
    results = doc["publication_proxy"]
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        peers = g["groups"]["other48"]
        panels = partitions(peers)
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            flipped = {
                (r["origin"], r["city"])
                for r in mirror[s][group]["ledger"]
                if "F" in r["actions"]
            }
            limits = {
                (r["origin"], r["city"]): r["fit"]["value"]
                for r in span[s][group]["ledger"]
            }
            values = {}
            eligible = set()
            seq = []
            for i, w in enumerate(g["windows"]):
                if keys[0] not in w["cities"]:
                    continue
                t = w["origin"]
                seq.append(t)
                m = ix(t) - (2 if s == "initial" else 1)
                assert (
                    ix(w["reference_month"]) == m
                    and dates[m] <= w["issued_on"] < dates[m + 1]
                )
                ready = i >= 20 and m - 38 >= min(prices)
                if ready:
                    assert all(dates[u] <= w["issued_on"] for u in range(m - 38, m + 1))
                    complete = set.intersection(
                        *(set(prices[u]) for u in range(m - 38, m + 1))
                    )
                    ready = set(peers) <= complete
                for k in keys:
                    j = t, k
                    v = fs[s, t, k].copy()
                    f = v["R"]
                    b = limits.get(j)
                    cap = (
                        -f / 2
                        if j in flipped
                        else sign(f) * b
                        if b and 0 < b < abs(f)
                        else f
                    )
                    v["cap"] = cap
                    v.update(dict.fromkeys("PBCD", cap))
                    values[j] = v
                    if not ready or k not in complete or sign(f) != -1:
                        continue
                    if sign(fs[s, g["windows"][i - 1]["origin"], k]["R"]) != 1:
                        continue
                    eligible.add(j)
                    r = rows[j]
                    assert (
                        r["stage"] == s
                        and ix(r["month"]) == m
                        and r["issued"] == w["issued_on"]
                    )
                    assert (
                        r["R"] == f
                        and r["cap"] == cap
                        and r["overlap"] == (j in flipped)
                    )
                    weights = verify_votes(r, peers, panels, fs, prices)
                    if weights:
                        explain(r, weights, fs, prices, truth)
                    assert r["value"] == min(abs(cap), abs(f) / 2)
                    for a in r["actions"]:
                        v[a] = r["value"]
                    assert r["net"] == sign(truth[j])
                    assert r["adverse"] == sign(
                        prod(2 * prices[u][k] - 1 for u in range(ix(t) + 1, ix(t) + 7))
                        - 2000**6
                    )
            assert eligible == rows.keys()
            assert {j for j, r in rows.items() if "D" in r["actions"]} == {
                (r["origin"], r["city"])
                for r in prev[s][group]["ledger"]
                if "B" in r["actions"]
            }
            pairs[group].extend(rows.values())
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
                ("outside", [t for t in seq if outside(t)]),
                ("other", seq),
            ):
                cells = [
                    (t, k) for t in batch for k in keys if tag != "other" or k != "北京"
                ]
                check_scores(q[tag], cells, values, truth, rows)
    for group, batch in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(batch)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
