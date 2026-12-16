"""Reconstruct direction votes by enumerating the frozen training memberships."""

from collections import defaultdict
from fractions import Fraction
from statistics import median

import pytest

from tests.analysis.test_city_resale_chainbias_replay import BOX, donors, rebuild
from tests.analysis.test_city_resale_chainbias_replay import LAST as PARENT
from tests.analysis.test_city_resale_chainbias_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-chainvote-20261216-v1.json"
SHA = "488cba35a53802ef7eeb5dc2f240d005cf140630db79bd53c8fcc424f64cf45f"


def validate(g, z, parent, data, prices, dates, lag):
    calls, labels = rebuild(g, parent, data, prices, dates, lag)
    states = {}
    for w in g["windows"]:
        t = w["origin"]
        for k, r in data.get(w["reference_month"], {}).items():
            if r and sign(calls[t, k]):
                states[t, k] = (
                    sign(calls[t, k]),
                    *(
                        int(q["joint"][0] > 1e-12) - int(q["joint"][1] < -1e-12)
                        for q in r[:2]
                    ),
                )
    expected = {}
    cache = {}
    origins = [w["origin"] for w in g["windows"]]
    for t, (last, rows) in parent["corrections"].items():
        stop = origins.index(last) + 1
        past = origins[stop - 36 : stop]
        assert len(past) == 36 and ix(last) + 6 < ix(t) - lag
        for k, v in rows.items():
            peers = donors(g["groups"], k)
            key = states[t, k]
            votes, sizes = [], []
            for u in past:
                if (u, peers) not in cache:
                    by = defaultdict(list)
                    for q in peers:
                        if (u, q) in states:
                            by[states[u, q]].append(q)
                    cache[u, peers] = by
                ids = cache[u, peers].get(key)
                if ids:
                    sizes.append(median(abs(calls[u, j]) for j in ids))
                    votes.append(
                        Fraction(
                            sum(sign(labels[u, j]) == -key[0] for j in ids), len(ids)
                        )
                    )
            assert len(votes) == v["n"]
            typical = median(sizes)
            shift = v["local"]
            rate = sum(votes) / len(votes)
            flip = sign(calls[t, k] + shift) == -key[0]
            strict = flip and (-key[0] * shift - typical) > 1e-10
            actions = (
                ("P" if flip and rate > 0.5 else "")
                + ("B" if strict else "")
                + ("C" if rate > 0.5 else "")
                + ("D" if flip else "")
            )
            expected.setdefault(t, {})[k] = {
                "months": len(votes),
                "actions": actions,
                "shift": shift,
                "typical": typical,
                "vote": [rate.numerator, rate.denominator],
            }
    assert z["rows"] == expected
    verify_stats(z, g, labels, expected)
    for name, q in z["signal"].items():
        for h, entry in q["crossings"].items():
            found = [
                r
                for t, rows in expected.items()
                for k, r in rows.items()
                if k in g["groups"][name]
                and "D" in r["actions"]
                and -sign(calls[t, k]) * sign(labels[t, k]) == int(h)
            ]
            assert entry["n"] == len(found)
            assert entry["typical"] == sum("B" in r["actions"] for r in found)
            assert entry["rate"] == (
                float(sum(Fraction(*r["vote"]) for r in found) / len(found))
                if found
                else None
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_chainvote():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    data = read(BOX)["log_bounds"]
    prior = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        validate(
            base[s], doc["publication_proxy"][s], prior[s], data, prices, dates, lag
        )
