"""Independent matched-session replicas from raw cents; check every price endpoint."""

import json
from fractions import Fraction
from itertools import permutations
from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_citybank_replay import BIG, FACTS
from tests.analysis.test_city_resale_depositcurve_replay import checked, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_openingclock_replay import LAST as PARENT
from tests.analysis.test_city_resale_openingclock_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankedge-20261216-v1.json"
SHA = "7da5488e1dbe32d1edfe23717644245b298d5924c72d4857a43b8a6c64273921"


def reconstruct(data, left, right):
    new = [d for d in data["days"] if left < d < right]
    if not new:
        return None
    old = [d for d in data["days"] if d < left][-len(new) :]
    if len(new) != len(old):
        return None
    books = {k: b["cents"] for k, b in data["banks"].items()}
    keep = {
        k
        for k, q in books.items()
        if sum(t < old[0] for t in q) >= 21 and all(d in q for d in old + new)
    }
    if not BIG <= keep or len(keep - BIG) < 3:
        return None
    votes = {k: [[0, 0], [0, 0]] for k in keep - BIG}
    for i, dates in enumerate((old, new)):
        for t in dates:
            r = {k: Fraction(*reversed(books[k][t])) - 1 for k in keep}
            for k, parts in votes.items():
                for j, ids in enumerate((BIG, keep - BIG - {k})):
                    s = sorted(r[p] for p in ids)
                    diff = 2 * r[k] - s[len(s) // 2] - s[(len(s) - 1) // 2]
                    parts[i][j] += int(diff > 0) - int(diff < 0)
    return {
        "early": left,
        "late": right,
        "n": len(new),
        "old": [old[0], old[-1]],
        "new": [new[0], new[-1]],
        "votes": votes,
    }


def pairs(stable, quotes, values):
    pairs = []
    for a, b in permutations(sorted(stable), 2):
        v = quotes["votes"]
        if (
            stable[a] == stable[b]
            and v[a][1][1] > v[b][1][1]
            and v[a][0][1] < v[b][0][1]
        ):
            pairs.append(values[a] - values[b])
    return np.array(pairs)


def compare(by, ref):
    assert by.keys() == ref["contrasts"].keys()
    table = []
    for t, pairs in by.items():
        rec = ref["contrasts"][t]
        assert len(pairs) == rec["n"]
        if len(pairs):
            val = np.mean(pairs, axis=0)
            np.testing.assert_allclose(val, rec["mean"], atol=1e-10)
            table.append([*val, 1])
        else:
            assert rec["mean"] is None
            table.append([0] * 7)
    a = np.array(table)
    assert (
        sum(map(len, by.values())) == ref["pairs"] and a[:, -1].sum() == ref["months"]
    )
    np.testing.assert_allclose(a[:, :6].sum(0) / ref["months"], ref["mean"], atol=1e-10)
    n = len(a)
    ix0 = np.random.default_rng(20261216).choice(n, (4000, -(-n // 12)))
    acc = np.zeros((4000, 7))
    for j in range(n):
        acc += a[(ix0[:, j // 12] + j % 12) % n]
    ok = acc[:, 6] > 0
    assert (~ok).sum() == ref["empty"]
    draws = acc[ok, :6] / acc[ok, 6:]
    np.testing.assert_allclose(
        np.percentile(draws, [2.5, 97.5], axis=0), ref["ci"], atol=1e-10
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_intervals():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    data = json.loads(checked(FACTS, doc))

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        init = stage == "initial"
        early = panel["revision" if init else "initial"]["windows"]
        z = doc["publication_proxy"][stage]
        moves = {}
        labels = {}
        by = {k: {} for k in ("all", "late", "others", "excluded")}
        for i, w in enumerate(g["windows"]):
            t = w["origin"]
            m = ix(t)
            q = m - 1 - int(init)
            assert ix(w["reference_month"]) == q
            assert w["issued_on"] == (t if init else dates[q])
            prev = early[i - int(init)] if i or not init else None
            if prev:
                assert ix(prev["origin"]) == m - int(init)
                assert prev["issued_on"] < w["issued_on"]
                assert ix(prev["reference_month"]) == m - 2
            bank = (
                reconstruct(data, prev["issued_on"], w["issued_on"]) if prev else None
            )
            stable = {}
            values = {}
            for k, c in w["cities"].items():
                v = [prices[m + d][k] for d in range(7)]
                y = labels[t, k] = (prod(v[1:]) - 10**18) / 10**16
                if not bank or k not in bank["votes"] or k not in prev["cities"]:
                    continue
                h = sign(c["forecast_pct"]["A"])
                if not h or sign(prev["cities"][k]["forecast_pct"]["A"]) != h:
                    continue
                stable[k] = h
                values[k] = np.array(
                    [
                        (v[0] - 1000) / 10,
                        (v[6] - 1000) / 10,
                        (v[6] - v[0]) / 10,
                        y,
                        sign(y),
                        sign(y) - sign(prod(v[:6]) - 10**18),
                    ]
                )
                if sign(prices[q][k] - 1000) != -h:
                    continue
                a, b = [[sign(x) * h for x in part] for part in bank["votes"][k]]
                flags = (
                    ("P" if a == [1, 1] and b == [-1, -1] else "")
                    + ("B" if b == [-1, -1] else "")
                    + ("C" if a == [-1, -1] else "")
                    + ("D" if a == [-1, -1] and b == [1, 1] else "")
                )
                if flags:
                    moves.setdefault(t, {})[k] = {
                        "actions": flags,
                        "month": w["reference_month"],
                    }
            assert z["intervals"][t] == {"quotes": bank, "stable": stable}
            full = by["all"][t] = pairs(stable, bank, values)
            by["others"][t] = pairs(
                {k: v for k, v in stable.items() if k != "北京"}, bank, values
            )
            by["excluded"][t] = (
                [] if w["reference_month"] in ("2022-05", "2022-11") else full
            )
            if t[:4] >= "2022":
                by["late"][t] = full
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for tag, group in by.items():
            compare(group, z["mechanism"][tag])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
