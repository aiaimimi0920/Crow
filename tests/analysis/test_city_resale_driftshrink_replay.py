"""Independent per-city reconstruction, stress tests and paired circular draws."""

from collections import Counter
from math import prod
from statistics import median

import numpy as np
import pytest

from tests.analysis.test_city_resale_citydrift_replay import LAST as PARENT
from tests.analysis.test_city_resale_citydrift_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_citydrift_replay import settle_panel
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables

LAST = "city-resale-driftshrink-20261216-v1.json"
SHA = "1afb1ab2e38dae316fd23dc625474fb1a20d3726f93292f736c687a437f3b51f"


def rebuild(g, z, prices, dates, lag):
    target, labels, calls, _, rel = settle_panel(g, prices)
    donors = set(g["groups"]["donors"]) - {"兰州"}
    forecasts, book, archive = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        past = [archive[j] for j in range(m - 37, m - 6, 6) if j in archive]
        moves = {}
        if len(past) == 6:
            assert max(dates[j] for j in range(m - 36, m)) < w["issued_on"]
            center = median(calls[t, k] for k in donors)
            moves = {
                k: median(rel[u, k] for u in past) for k in target if sign(calls[t, k])
            }
            book[t] = [center, moves]
        for k in w["cities"]:
            a = calls[t, k]
            p = d = a
            if k in moves:
                x = a - 0.5 * moves[k]
                y = 0.5 * a + 0.5 * center
                if sign(x):
                    p = x
                if sign(y):
                    d = y
            forecasts[t, k] = [
                a,
                p,
                abs(d) * sign(a) if k in moves else a,
                abs(p) * sign(a) if k in moves else a,
                d,
            ]
        if t >= "2013-05":
            archive[ix(t)] = t
    assert z["corrections"] == book
    return forecasts, labels, book


def verify(q, ts, keys, prices, f, y, book):
    metrics = []
    stress = {a: Counter(saved=0, lost=0, spaced=0, adverse=0) for a in "PD"}
    last = {}
    for t in ts:
        cells = []
        for k in keys:
            v = f[t, k]
            h = sign(v[0])
            actual = sign(y[t, k])
            cells.append(
                [
                    [
                        sign(x) == actual,
                        abs(x - y[t, k]),
                        sign(x) != 0,
                        sign(x) != h,
                        k in book.get(t, [0, {}])[1],
                    ]
                    for x in v
                ]
            )
            for a, x in [("P", v[1]), ("D", v[-1])]:
                if sign(x) == h:
                    continue
                gain = actual * sign(x)
                delta = (
                    prod(prices[j][k] * 2 + h for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                stress[a].update(
                    saved=int(gain > 0),
                    lost=int(gain < 0),
                    adverse=sign(delta) * sign(x),
                )
                if ix(t) - last.get((a, k), 0) >= 6:
                    stress[a]["spaced"] += gain
                    last[a, k] = ix(t)
        metrics.append(cells)
    assert stress == q["stress"]
    x = np.array(metrics)
    outside = [
        not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(ix(t) - 5, ix(t) + 6)
        )
        for t in ts
    ]
    for part, b in [
        ("all", x),
        ("recent", x[-70:]),
        ("outside", x[outside]),
        ("late", x[[t >= "2022" for t in ts]]),
        ("no_beijing", x[:, [k != "北京" for k in keys]]),
    ]:
        cells = b.reshape(-1, 5, 5)
        wrong = cells[cells[:, 0, 0] == 0]
        result = q[part]
        assert result["n"] == len(cells) and result["adjustable"] == sum(cells[:, 0, 4])
        for i, k in enumerate("APBCD"):
            r = result["scores"][k]
            assert r["hits"] == sum(cells[:, i, 0]) and r["directional_n"] == sum(
                cells[:, i, 2]
            )
            assert r["mae_pp"] == pytest.approx(cells[:, i, 1].mean(), abs=1e-10)
            if i:
                assert result["wrong_delta"][k] == pytest.approx(
                    (wrong[:, i, 1] - wrong[:, 0, 1]).sum(), abs=1e-9
                )
            if k in "PD":
                assert result["changes"][k] == sum(cells[:, i, 3])
    n = len(ts)
    rng = np.random.default_rng(20261216)
    starts = rng.integers(n, size=(4000, (n + 11) // 12))
    samples = np.hstack([(s[:, None] + range(12)) % n for s in starts.T])[:, :n]
    for pair in ("PA", "PD", "DA", "CA", "CB", "BA"):
        i, j = map("APBCD".index, pair)
        diff = (x[:, :, i, :2] - x[:, :, j, :2]) * [1, -1]
        monthly = diff.mean(axis=1)
        years = Counter()
        for t, delta in zip(ts, diff, strict=True):
            years[t[:4]] += int(delta[:, 0].sum())
        r = q["pairs"][pair]
        assert r["net"] == sum(years.values()) == r["drop_year"] + max(years.values())
        np.testing.assert_allclose(monthly.mean(axis=0), r["mean"], atol=1e-12)
        ci = np.percentile(monthly[samples].mean(axis=1), [2.5, 97.5], axis=0)
        np.testing.assert_allclose(ci, r["ci"], atol=1e-12)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_driftshrink():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        f, y, book = rebuild(g, z, prices, dates, lag)
        origins = [w["origin"] for w in g["windows"]]
        for name, q in z["results"].items():
            verify(
                q,
                origins if name == "primary" else origins[19:],
                g["groups"][name],
                prices,
                f,
                y,
                book,
            )
