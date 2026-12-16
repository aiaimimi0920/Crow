"""Independent ordered-pair learner and calibration-score reconstruction."""

from collections import defaultdict
from fractions import Fraction
from itertools import permutations
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_bankfork_replay import LAST as FORK
from tests.analysis.test_city_resale_bankpool_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankpool_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankjudge-20261216-v1.json"
SHA = "d13f182999b5e88c67efab3a7475fa334ebc3d40878ed6feffe55f30a6016ad9"


def calibration(q, keys, seq, loss):
    for tag, v in q.items():
        data = []
        for w in seq:
            t = w["origin"]
            if tag == "late" and t < "2022-01":
                continue
            rows = [loss[t, k] for k in keys if (t, k) in loss]
            data.append(np.sum(rows, axis=0) if rows else np.zeros(6))
        x = np.array(data)
        totals = x.sum(axis=0)
        assert tuple(totals[:2]) == (v["n"], v["errors"])
        assert [v["brier"][k] for k in "PBCD"] == pytest.approx(totals[2:] / totals[0])
        n = len(x)
        starts = np.random.default_rng(20261216).integers(n, size=(4000, -(-n // 12)))
        idx = np.hstack([s[:, None] + range(12) for s in starts.T])[:, :n] % n
        a = x[idx].sum(axis=1)
        assert v["empty"] == sum(a[:, 0] == 0)
        a = a[a[:, 0] > 0]
        gains = a[:, 3:] / a[:, :1] - a[:, 2:3] / a[:, :1]
        assert np.allclose(v["ci"], np.percentile(gains, [2.5, 97.5], axis=0))


def check(g, z, prior, fork, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    labels, values, moves, rates, loss, stats = {}, {}, {}, {}, {}, {}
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
            values[t, k] = [
                prod(prices[j][k] for j in range(m - 2, m + 1)),
                r["forecast_pct"]["A"],
            ]
        for side, ref in prior["months"][t].items():
            h = int(side)
            for u in ref["P"]:
                assert (
                    ix(u) + 6 < m
                    and max(dates[j] for j in range(ix(u) + 1, ix(u) + 7))
                    < w["issued_on"]
                )
                if (u, h) in stats:
                    continue
                group = [k for k in donors if sign(values[u, k][1]) == h]
                n = len(group)
                actual = {k: sign(labels[u, k]) for k in group}
                a = b = count = 0
                for i, j in permutations(group, 2):
                    if actual[i] == 1 and actual[j] == -1:
                        count += 1
                        a += sign(values[u, i][0] - values[u, j][0])
                        b += sign(values[u, i][1] - values[u, j][1])
                den = n * (n - 1)
                stats[u, h] = [
                    Fraction(sum(x != h and bool(x) for x in actual.values()), n),
                    Fraction(a, den),
                    Fraction(b, den),
                    Fraction(0),
                    Fraction(count, 2 * den),
                ]
            rates.setdefault(t, {})[side] = [
                str(mean(v)) for v in zip(*(stats[u, h] for u in ref["P"]), strict=True)
            ]
        records = defaultdict(list)
        for i, j, info in fork[t][1]:
            if not info:
                continue
            h = sign(values[t, i][1])
            d, a, b, _, c = map(Fraction, rates[t][str(h)])
            for k, other in [(i, j), (j, i)]:
                diff = [
                    sign(x - y)
                    for x, y in zip(values[t, k], values[t, other], strict=True)
                ]
                records[k].append(
                    [
                        d - h * diff[0] * a,
                        d - h * diff[1] * b,
                        d,
                        d + h * c * (-1 if k == i else 1),
                    ]
                )
        for k, items in records.items():
            risks = [mean(v) for v in zip(*items, strict=True)]
            actions = "".join(a for a, p in zip("PBCD", risks, strict=True) if p > 0.5)
            assert ("D" in actions) == ("P" in prior["rows"][t][k]["actions"])
            moves.setdefault(t, {})[k] = {
                "actions": actions,
                "scores": dict(zip("PBCD", map(str, risks), strict=True)),
            }
            y = int(sign(values[t, k][1]) * sign(labels[t, k]) < 0)
            loss[t, k] = [1, y, *[float((p - y) ** 2) for p in risks]]
    assert rates == z["rates"] and moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        calibration(q["losses"], g["groups"][name], seq, loss)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankjudge():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    fork = read(FORK)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(
            base[s],
            doc["publication_proxy"][s],
            prior[s],
            fork[s]["pairs"],
            dates,
            prices,
            lag,
        )
