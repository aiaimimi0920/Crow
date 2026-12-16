"""Recover the missing cell from historical donor calls and check the full contrast."""

from collections import defaultdict
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernblock_replay import design, fitting
from tests.analysis.test_city_resale_fernpanel_replay import LAST as PANEL
from tests.analysis.test_city_resale_fernpanel_replay import SHA as PANEL_SHA
from tests.analysis.test_city_resale_ferntwin_replay import LAST as PARENT
from tests.analysis.test_city_resale_ferntwin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_ferntwin_replay import TWIN
from tests.analysis.test_city_resale_turnfern_replay import (
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    probability,
    sign,
    target,
    vectors,
)

LAST = "city-resale-ferngrid-20261216-v1.json"
SHA = "505303849e13cb708fa178adeff58392cccde2b0096bf7397a1a84ac5fc5029d"
ARMS = ("E", "FR", "FT", "SR", "ST")
MATRIX = np.array(
    [
        [1, 0, 0, -1, 0],
        [1, -1, 0, 0, 0],
        [0, 0.5, 0.5, -0.5, -0.5],
        [0, 0.5, -0.5, -0.5, 0.5],
    ]
)


def refit(s, g, z, fs, prices, dates, truth, twin):
    donors = g["groups"]["market16"]
    keys = g["groups"]["primary"] + g["groups"]["other48"]
    calls = fs.copy()
    for w in twin["windows"][19:]:
        for k in donors:
            key = s, w["origin"], k
            f = w["cities"][k]["forecast_pct"]
            assert f["T"] == f["L"]
            calls[key] = {**fs[key], "R": f["T"]}
    feats = vectors(g, s, calls, prices, dates, donors, keys)
    evidence = z["evidence"]["simple"]
    trace = evidence["trace"]
    active = fitting(evidence, trace, g, s, dates, calls, truth, donors)
    issued = {(t, k): (p, u) for t, k, p, u in trace}
    pool = defaultdict(list)
    result = {}
    for w in g["windows"][20:]:
        t = w["origin"]
        m = ix(w["reference_month"])
        ticks = {
            k: prod(prices[j][k] for j in range(m - 2, m + 1)) for k in keys + donors
        }
        valid = [u for u in pool if ix(u) + 6 < m]
        assert all(
            dates[j] < w["issued_on"]
            for u in valid
            for j in range(ix(u) + 1, ix(u) + 7)
        )
        records = [(bits, 1 / len(pool[u]), y) for u in valid for bits, y in pool[u]]
        memo = {}
        for k in donors + keys:
            if (t, k) not in feats:
                continue
            f = calls[s, t, k]["R"]
            bits = tuple(feats[t, k])
            u = (
                1 + mean(sign(f) * sign(ticks[c] - ticks[k]) for c in donors if c != k)
            ) / 2
            if len(valid) >= 12 and bits not in memo:
                memo[bits] = probability(records, bits)
            p = memo.get(bits)
            if k in donors:
                pool[t].append((bits, target(f, truth[t, k])))
                if p is not None:
                    base, rank = issued.pop((t, k))
                    np.testing.assert_allclose(base, p[:, 2], atol=6e-13, rtol=0)
                    assert rank == pytest.approx(u, abs=1e-15)
                continue
            b = t[:4] + ("-01" if int(t[5:7]) <= 6 else "-07")
            coeff = evidence["fits"][b]["coef"]
            if coeff is not None:
                x = design(active[t] + [(sign(f), u - 0.5)])[-1]
                result[t, k] = np.clip(
                    round(float(p[0, 2]), 12) + x @ np.array(coeff)[:3, 0], 0, 1
                )
    assert not issued
    return result


def verify_stats(v, batch, n, base):
    assert v["prior"] == len(batch)
    data = [r for r in batch if r["grid"]]
    assert v["n"] == len(data)

    def end(rows):
        return sum((r["endpoints"][0] - r["endpoints"][1]) * r["net"] for r in rows)

    assert v["total"] == end(batch) and v["excluded"] == end(batch) - end(data)
    q = v["study"]
    if not data:
        assert q is None
        return
    months = defaultdict(lambda: np.zeros(5))
    folds = defaultdict(lambda: np.zeros(2))
    for r in data:
        for i, name in enumerate(r["names"]):
            for j, (a, b) in enumerate((("FR", "SR"), ("FT", "ST"))):
                change = (r["grid"][a][i] > 0.5) - (r["grid"][b][0] > 0.5)
                folds[name][j] += r["net"] * change / len(r["names"])
    for name in folds:
        np.testing.assert_allclose(q["folds"][name], folds[name], atol=1e-12)
    for i, arm in enumerate(ARMS):
        risk = defaultdict(list)
        vals = np.zeros(4)
        for r in data:
            probs = np.asarray(r["grid"][arm])
            f = np.mean(probs > 0.5)
            vals += f * np.array([1, r["net"], r["adverse"], r["delta"]])
            months[ix(r["origin"])][i] += f * r["net"]
            risk[r["origin"]].append(np.mean((probs - r["truth"][0]) ** 2))
        got = q["cells"][arm]
        assert [
            got[a] for a in ("actions", "net", "adverse", "delta")
        ] == pytest.approx(vals)
        assert got["coverage"] == base["coverage"]
        assert got["hits"] == pytest.approx(base["hits"] + vals[1])
        assert got["mae"] == pytest.approx(base["mae"] + vals[-1] / n)
        assert got["row"] == pytest.approx(mean(x for b in risk.values() for x in b))
        assert got["month"] == pytest.approx(mean(map(mean, risk.values())))
    for j, vec in q["effects"].items():
        np.testing.assert_allclose(
            vec, MATRIX @ np.array([q["cells"][a][j] for a in ARMS]), atol=1e-12
        )
    assert {ix(t) for t in q["monthly"]} == set(months)
    for t, vec in q["monthly"].items():
        np.testing.assert_allclose(vec, MATRIX @ months[ix(t)], atol=1e-12)
    gains = np.array([MATRIX @ months[t] for t in range(min(months), max(months) + 7)])
    best = np.max([gains[j : j + 6].sum(axis=0) for j in range(len(gains) - 5)], axis=0)
    np.testing.assert_allclose(q["drop_six"], gains.sum(axis=0) - best, atol=1e-12)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_grid():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][PANEL] == PANEL_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    prior = load(PANEL, PANEL_SHA)["publication_proxy"]
    twin = load(TWIN, doc["inputs"][TWIN])["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        truth = outcomes(s, g, prices, dates)
        st = refit(s, g, z, fs, prices, dates, truth, twin[s])
        for group in ("primary", "other48"):
            q = z[group]
            expected = [
                (a, b)
                for a, b in zip(
                    prior[s][group]["ledger"], parent[s][group]["ledger"], strict=True
                )
                if b["p"] and b["simple"]
            ]
            for r, (a, b) in zip(q["ledger"], expected, strict=True):
                for j in ("origin", "city", "R", "truth", "net", "adverse", "delta"):
                    assert r[j] == a[j] == b[j]
                assert r["endpoints"] == [
                    int("P" in a["actions"]),
                    int(b["simple"][0][2] > 0.5),
                ]
                key = r["origin"], r["city"]
                if key not in st:
                    assert r["grid"] is None
                    continue
                d = r["grid"]
                assert abs(d["ST"][0] - st[key]) < 1.6e-12
                assert d["E"] == [a["p"][0][2]] and d["SR"] == [b["simple"][0][2]]
                names = sorted(b["versions"]["T"])
                assert d["FR"] == [a["folds"][j]["p"][0][2] for j in names]
                assert d["FT"] == [b["versions"]["T"][j]["p"][0][2] for j in names]
            for tag, n in (
                ("all", 175 if group == "primary" else 156),
                ("recent", 70),
                ("late", 52),
            ):
                v = q[tag]
                assert v["base"] == parent[s][group][tag]["scores"]["R"]
                assert v["denominator"] == n * len(g["groups"][group])
                rows = [
                    r for r in q["ledger"] if r["origin"] >= g["windows"][-n]["origin"]
                ]
                verify_stats(v["full"], rows, v["denominator"], v["base"])
                verify_stats(
                    v["outside"],
                    [r for r in rows if r["origin"][:7] != "2021-07"],
                    v["denominator"],
                    v["base"],
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
