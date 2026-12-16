"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load
from tests.analysis.test_city_resale_paceband_replay import LAST as PARENT
from tests.analysis.test_city_resale_paceband_replay import SHA as PARENT_SHA

LAST = "city-resale-pacefade-20261216-v1.json"
SHA = "3cecc69aa7651d26be3f55e5232a179b68130c173050c5cd11aa632f74e5bbe6"

from math import prod

from tests.analysis.test_city_resale_paceband_replay import paths as original
from tests.analysis.test_city_resale_paceband_replay import verify


def paths(stage, g, dates, prices):
    old = original(stage, g, dates, prices)
    earlier = {}
    out = {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(w["reference_month"])
        for k, r in w["cities"].items():
            f = r["forecast_pct"]["A"]
            earlier[ix(t), k] = f
            if k not in old.get(t, {}):
                continue
            before = earlier.get((ix(t) - 3, k), 0)
            h = 1 if f > 0 else -1
            prev = old[t][k]
            b = 2 * f - prev["C"]
            c = 2 * f - prev["B"]
            changes = []
            for j in (m - 5, m - 2):
                changes.append(
                    [
                        prod(prices[i][k] + eps for i in range(j, j + 3))
                        for eps in (-0.5, 0.5)
                    ]
                )
            slower = (
                changes[1][1] < changes[0][0]
                if h == 1
                else changes[1][0] > changes[0][1]
            )
            use = slower and abs(b) < abs(f) and before / f > 1
            p = b if use else f
            d = -f / 2 if use and before / f > 2 else p
            out.setdefault(t, {})[k] = {"P": p, "B": b, "C": c, "D": d}
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_pacefade():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    verify(doc, paths)
