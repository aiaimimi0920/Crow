"""Recompute within-class ranks from the price tables and the donor masks."""

from collections import defaultdict
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernprior_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernprior_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    all_turns,
    check_scores,
    context,
    ix,
    load,
    outcomes,
    plans,
    reconstruct,
)

LAST = "city-resale-fernrank-20261216-v1.json"
SHA = "52f9312fcd4d74df5d9d85a1f895f0b9ed248d1f03cb156b8fe50abd39f9c52d"


def compare(cells, v):
    rates = defaultdict(list)
    budget = ceiling = 0
    mixed = 0
    sums = np.zeros((3, 2))
    for b in cells:
        wins = [r for r in b if r["net"] == 1]
        losses = [r for r in b if r["net"] == -1]
        if wins and losses:
            mixed += 1
            ceiling += min(len(wins), len(losses))
            diffs = np.subtract.outer([r["x"] for r in wins], [r["x"] for r in losses])
            rates[b[0]["origin"]].append(float((1 + np.sign(diffs).mean()) / 2))
        high = [r for r in b if r["end"] == "high"]
        low = [r for r in b if r["end"] == "low"]
        if high:
            budget += 1
            for i, part in enumerate((high, low, b)):
                sums[i] += np.mean([[r["net"], r["delta"]] for r in part], axis=0)
    assert v["months"] == len({b[0]["origin"] for b in cells})
    assert v["rows"] == sum(map(len, cells))
    assert v["classes"] == len(cells)
    assert (v["mixed"], v["ceiling"], v["pairs"]) == (mixed, ceiling, budget)
    for i, k in enumerate(("high", "low", "uniform")):
        assert v["comparison"][k] == pytest.approx(sums[i], abs=1e-10)
    monthly = {t: mean(a) for t, a in rates.items()}
    assert v["by_month"] == pytest.approx(monthly)
    spaced = []
    for t in sorted(monthly):
        if all(ix(t) - ix(u) >= 6 for u in spaced):
            spaced.append(t)
    assert v["spaced"] == spaced
    if monthly:
        assert v["auc"] == pytest.approx(mean(monthly.values()))
        assert v["spaced_auc"] == pytest.approx(mean(monthly[t] for t in spaced))
    else:
        assert v["auc"] is v["spaced_auc"] is None


def verify(rows, expected, truth, prices, acts):
    groups = defaultdict(list)
    for r in rows:
        t, k = key = r["origin"], r["city"]
        a = expected.pop(key)
        assert key in acts
        m = ix(a["month"])
        x = -a["h"] * (prod(prices[j][k] for j in range(m - 2, m + 1)) - 10**9)
        assert r["x"] == x and a["bits"] == r["bits"]
        assert r["alert"] == ("P" in a["actions"])
        assert r["net"] == a["net"] and r["adverse"] == a["adverse"]
        f, y = a["R"], truth[key]
        assert r["delta"] == pytest.approx(abs(y + f / 2) - abs(y - f))
        if a["p"] is not None:
            np.testing.assert_allclose(a["p"], r["p"], atol=6e-13, rtol=0)
            groups[t, a["h"], tuple(a["bits"])].append(r)
        else:
            assert r["p"] is None and not r["actions"] and not r["end"]
    assert not expected
    for b in groups.values():
        vals = [r["x"] for r in b]
        ok = len(b) > 1 and vals.count(min(vals)) == vals.count(max(vals)) == 1
        for r in b:
            side = ""
            if ok:
                if r["x"] == max(vals):
                    side = "high"
                if r["x"] == min(vals):
                    side = "low"
            assert r["end"] == side
            flags = {"high": "PC", "low": "BD", "": ""}[side] if r["alert"] else ""
            assert r["actions"] == flags
            acts[r["origin"], r["city"]] = flags
    return [b for b in groups.values() if len(b) > 1]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_continuous_ranking():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            expected = reconstruct(s, g, fs, truth, dates, prices, keys, donors)
            seq, acts = all_turns(g, s, keys, fs)
            q = doc["publication_proxy"][s][group]
            groups = verify(q["ledger"], expected, truth, prices, acts)
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                for name, stats in v["collisions"].items():
                    cells = [
                        b
                        for b in groups
                        if b[0]["origin"] in batch
                        and (not name.startswith("alerts") or b[0]["alert"])
                        and (
                            not name.endswith("outside")
                            or ix(b[0]["origin"]) != ix("2021-07")
                        )
                    ]
                    compare(cells, stats)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
