"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import LAST as PARENT
from tests.analysis.test_city_resale_fanbrake_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load, outcomes

LAST = "city-resale-fanmarket-20261216-v1.json"
SHA = "f4c42f1f61942af4e75a478428fff603d4336cb203d10ab85bb8a4c6c1c299f8"

from itertools import combinations
from math import fsum

from tests.analysis.test_city_resale_fanbrake_replay import blocks, check, context
from tests.analysis.test_city_resale_fanbrake_replay import rebuild as previous


def votes(vector, h, width, lag):
    edges = []
    for i, j in combinations(range(6), 2):
        a = h * vector[i] - width
        b = h * vector[j] + width
        if b + (b - a) / (j - i) * (6 + lag - j) < -1e-10:
            edges.append((i, j))
    return [len(edges), min(sum(k not in pair for pair in edges) for k in range(6))]


def rebuild(stage, g, dates, prices):
    moves = {}
    lag = 2 if stage == "initial" else 1
    old = previous(stage, g, dates, prices)
    for w in g["windows"]:
        t = w["origin"]
        dates6 = range(ix(t) - lag - 5, ix(t) - lag + 1)
        for k, r in old.get(t, {}).items():
            if "P" not in r["actions"]:
                continue
            h = w["cities"][k]["forecast_sign"]["A"]
            matches = []
            for tag in ("joint", "market16"):
                pool = (
                    set(g["groups"][tag])
                    .difference([k])
                    .intersection(*(set(prices[m]) for m in dates6))
                )
                assert len(pool) >= 8
                location = []
                relative = []
                for m in dates6:
                    xs = sorted(prices[m][q] for q in pool)
                    center = (xs[(len(xs) - 1) // 2] + xs[len(xs) // 2]) / 2
                    location.append(center - 1000)
                    relative.append(prices[m][k] - center)
                matches.append(
                    [votes(location, h, 0.5, lag), votes(relative, h, 1, lag)]
                )
            b = matches[0][0][1] >= 6 and matches[1][0][1] >= 6
            c = matches[0][1][1] >= 6 and matches[1][1][1] >= 6
            flags = "".join(
                a
                for a, ok in zip("PBCD", [b and c, b, c, not (b or c)], strict=True)
                if ok
            )
            moves.setdefault(t, {})[k] = {"counts": matches, "actions": flags}
    return moves


def expansion(doc, stage, g, prices, dates):
    z = doc["publication_proxy"][stage]
    labels = outcomes(stage, g, prices, dates)
    for group, r in z["expansion"].items():
        pool = set(g["groups"][group])
        gains = []
        right = wrong = 0
        for w in g["windows"][0 if group == "primary" else 19 :]:
            t = w["origin"]
            total = []
            for k in pool.intersection(z["rows"].get(t, {})):
                y = labels[t, k]
                f = w["cities"][k]["forecast_pct"]["A"]
                delta = abs(f + f / 2 - y) - abs(f - y)
                total.append(delta)
                if f * y > 0:
                    right += delta
                else:
                    wrong += delta
            gains.append(fsum(total) / len(pool))
        assert right == pytest.approx(r["right_sum"], abs=1e-9)
        assert wrong == pytest.approx(r["wrong_sum"], abs=1e-9)
        assert fsum(gains) / len(gains) == pytest.approx(r["all"], abs=1e-10)
        assert fsum(gains[-70:]) / 70 == pytest.approx(r["recent"], abs=1e-10)
        for width, ref in zip((12, 24), r["bands"], strict=True):
            assert blocks(gains, width) == pytest.approx(ref, abs=1e-10)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_fanmarket():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    check(doc, panel, dates, prices, rebuild)
    for stage, g in panel.items():
        expansion(doc, stage, g, prices, dates)
