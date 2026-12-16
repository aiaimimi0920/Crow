"""Independent frozen-input replay for bondmargin."""

from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_bondresidual_replay import LAST as PARENT
from tests.analysis.test_city_resale_bondresidual_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bondmargin-20261216-v1.json"
SHA = "e773d35ba29b879fca18c9ecb2d41bb6e98f1222dc60d09be3482bc38f9b63c8"


def verify_limits(z, rows):
    for tag, study in z.items():
        subset = [r for r in rows if tag == "all" or r["origin"] >= "2022-01"]
        for fields, variants in study.items():
            items = {
                i
                for i, r in enumerate(subset)
                if max(Fraction(r[a]) for a in fields) > 0
            }
            positives = {i for i in items if subset[i]["net"] == 1}
            for kind, proof in variants.items():
                split = {"single": (), "direction": ("h",), "history": ("h", "months")}[
                    kind
                ]

                def above(i, j, split=split, fields=fields, subset=subset):
                    a, b = subset[i], subset[j]
                    return all(a[k] == b[k] for k in split) and all(
                        Fraction(a[k]) <= Fraction(b[k]) for k in fields
                    )

                pairs = proof["pairs"]
                assert proof["n"] == len(items)
                assert len({i for pair in pairs for i in pair}) == 2 * len(pairs)
                for i, j in pairs:
                    assert i in positives and j in items and subset[j]["net"] == -1
                    assert above(i, j)
                outer = len(positives) - len(pairs)
                selected = set(proof["selected"])
                assert selected <= items and len(selected) == len(proof["selected"])
                assert all(not above(i, j) for i in selected for j in items - selected)
                assert (
                    outer == proof["max_net"] == sum(subset[i]["net"] for i in selected)
                )


def check(g, z, prior, prices, dates, lag):
    labels, moves, calls = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = r["forecast_pct"]["A"]
        last, batch = prior["corrections"].get(t, [None, {}])
        for k, rec in batch.items():
            assert ix(last) + 6 < m and dates[ix(last) + 6] < w["issued_on"]
            a = Fraction(str(calls[t, k]))
            x = Fraction(str(rec["local"]))
            y = Fraction(str(rec["overall"]))
            if x * a >= 0 and y * a >= 0:
                continue
            corrected = (a + 4 * x, a + 2 * x, a + 4 * y, a + 2 * x + 2 * y)
            act = "".join(
                b for b, val in zip("PBCD", corrected, strict=True) if val * a < 0
            )
            moves.setdefault(t, {})[k] = {
                "R": str(-x / a),
                "Y": str(-y / a),
                "months": rec["n"],
                "actions": act,
            }
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    groups = {}
    for name, q in z["signal"].items():
        rows = groups[name] = z["audit"][name]["ledger"]
        expected = {
            (t, k) for t, v in moves.items() for k in v if k in g["groups"][name]
        }
        assert len(rows) == len(expected)
        for r in rows:
            t, k = r["origin"], r["city"]
            expected.remove((t, k))
            assert all(r[j] == v for j, v in moves[t][k].items())
            assert r["h"] == sign(calls[t, k])
            assert r["net"] == -r["h"] * sign(labels[t, k])
        verify_limits(q["limits"], rows)
    frontier = []
    for r in groups["primary"]:
        if r["net"] > 0 and Fraction(r["R"]) > 0:
            cutoff = Fraction(r["R"])
            support = {}
            for name, rows in groups.items():
                gains = [v["net"] for v in rows if Fraction(v["R"]) >= cutoff]
                support[name] = {"n": len(gains), "net": sum(gains)}
            frontier.append(
                {
                    "origin": r["origin"],
                    "city": r["city"],
                    "factor": str(1 / cutoff),
                    "support": support,
                }
            )
    assert z["frontier"] == frontier


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bondmargin():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    prior = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], prior[s], prices, dates, lag)
