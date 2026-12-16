"""Independent counts, projection, correction and exhaustive coefficient replay."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations, pairwise
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bankfork_replay import LAST as FORK
from tests.analysis.test_city_resale_bankmonth_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankmonth_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bankmonth_replay import loss_check
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankpool-20261216-v1.json"
SHA = "31e2b51be8ede0bb63e969c9b818e49229c8cbcd75b92d868495feafc110e23f"
HALF = Fraction(1, 2)


def mean2(rows):
    return [mean(v) for v in zip(*rows, strict=True)]


def check(g, z, prior, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    history, labels, moves, book, summary = {}, {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        h = {}
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            h[k] = sign(r["forecast_pct"]["A"])
        if t >= "2013-05":
            history[t] = {a: [k for k in donors if h[k] == a] for a in (-1, 1)}
        seq = [
            u
            for u in history
            if ix(u) + 6 < m
            and max(dates[ix(u) + j] for j in range(1, 7)) < w["issued_on"]
        ][-36:]
        last, series = prior[t]
        assert last == (seq[-1] if seq else None)
        groups = defaultdict(list)
        for i, j, info in series:
            if info:
                assert len(seq) == 36 and h[i] == h[j]
                groups[h[i]].append((i, j, info))
        terms = defaultdict(lambda: defaultdict(list))
        book[t] = []
        assert set(z["months"][t]) == set(map(str, groups))
        for a, batch in groups.items():
            n = len(history[t][a])
            valid = [u for u in seq if len(history[u][a]) > 1]
            for u in valid:
                if (u, a) not in summary:
                    y = [sign(labels[u, k]) for k in history[u][a]]
                    total = len(y)
                    count = sum(i * j < 0 for i, j in combinations(y, 2))
                    summary[u, a] = (
                        Fraction(count * 2, total * (total - 1)),
                        Fraction(y.count(-a), total),
                    )
            selected = sorted(
                valid, key=lambda u: (abs(len(history[u][a]) - n), -ix(u))
            )[:12]
            assert z["months"][t][str(a)] == {
                "count": n,
                "P": selected,
                "D": valid[-12:][::-1],
            }
            p = mean2([summary[u, a] for u in selected])
            d = mean2([summary[u, a] for u in valid[-12:]])
            base = {
                (i, j): mean2([summary[u, a] for u, _ in info["selected"]])
                for i, j, info in batch
            }
            c = mean2(list(base.values()))
            for i, j, info in batch:
                assert base[i, j][0] == Fraction(info["b"])
                s = {}
                for arm, (split, err) in zip(
                    "PBCD", [p, base[i, j], c, d], strict=True
                ):
                    s[arm] = split
                    terms[i][arm].append((err, -a * split))
                    terms[j][arm].append((err, a * split))
                book[t].append((i, j, a, int(labels[t, i] * labels[t, j] < 0), s))
        for k, raw in terms.items():
            vals = {a: mean2(v) for a, v in raw.items()}
            flags = "".join(a for a, (d, s) in vals.items() if 4 * d + s > 2)
            moves.setdefault(t, {})[k] = {
                "actions": flags,
                "n": len(raw["P"]),
                "terms": {a: list(map(str, v)) for a, v in vals.items()},
            }
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    for tag, q in z["split"].items():
        loss_check(q, book, tag, "PBCD")
    for name in z["signal"]:
        expected = {
            (t, k) for t, v in moves.items() for k in v if k in g["groups"][name]
        }
        for row in z["audit"][name]["ledger"]:
            t, k = row["origin"], row["city"]
            expected.remove((t, k))
            assert row["terms"] == moves[t][k]["terms"]
            assert row["net"] == -row["h"] * sign(labels[t, k])
        assert not expected


def sweep(results, arm, ref):
    points = {Fraction(), HALF}
    events = defaultdict(list)
    for s, z in results.items():
        for key in z["signal"]:
            for row in z["audit"][key]["ledger"]:
                d, r = map(Fraction, row["terms"][arm])
                if r and 0 <= (HALF - d) / r <= HALF:
                    points.add((HALF - d) / r)
                events[s + ":" + key].append((d, r, row["net"]))
    points.update((a + b) / 2 for a, b in pairwise(sorted(points)))
    scores = [
        [
            str(x),
            {
                k: sum(net for d, r, net in rows if d + r * x > HALF)
                for k, rows in events.items()
            },
        ]
        for x in sorted(points)
    ]
    assert scores == ref["tests"]
    assert {k: max(v[k] for _, v in scores) for k in events} == ref["maximum"]
    assert ref["joint"] == max(min(v.values()) for _, v in scores)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankpool():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(FORK)["publication_proxy"]
    results = doc["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], results[s], prior[s]["pairs"], dates, prices, lag)
    for arm, q in doc["frontier"].items():
        sweep(results, arm, q)
