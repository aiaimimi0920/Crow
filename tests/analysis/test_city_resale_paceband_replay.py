"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_fanmarket_replay import LAST as PARENT
from tests.analysis.test_city_resale_fanmarket_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load, outcomes

LAST = "city-resale-paceband-20261216-v1.json"
SHA = "6455574992e3b2800d409eaa8a59fb8db154bcf7c19c3a84e46a68ba2daa258d"

from fractions import Fraction
from math import fsum, prod

from tests.analysis.test_city_resale_edge_replay import sign
from tests.analysis.test_city_resale_fanbrake_replay import blocks, context
from tests.analysis.test_city_resale_fanbrake_replay import rebuild as fan


def paths(stage, g, dates, prices):
    moves = {}
    lag = 2 if stage == "initial" else 1
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        for k, r in w["cities"].items():
            f = r["forecast_pct"]["A"]
            h = sign(f)
            if not h or not all(k in prices.get(i, {}) for i in range(m - 5, m + 1)):
                continue
            bounds = []
            for j in range(m - 5, m - 1):
                for eps in [-1, 1]:
                    triple = prod(2 * prices[i][k] + eps for i in range(j, j + 3))
                    bounds.append(float((Fraction(triple, 2000**3) ** 2 - 1) * 100))
            lower, upper = min(bounds), max(bounds)
            anchor = max(lower, min(upper, f)) * h
            size = abs(f)
            if lower <= f <= upper:
                continue
            change = max(-size / 2, min(size / 2, (anchor - size) / 2))
            new = f + h * change
            moves.setdefault(t, {})[k] = {
                "low": lower,
                "high": upper,
                "P": new,
                "B": h * min(size, abs(new)),
                "C": h * max(size, abs(new)),
                "D": -f / 2 if anchor < 0 else new,
            }
    return moves


def audit(z, g, labels, moves, alerts):
    for group, parts in z["results"].items():
        windows = g["windows"][0 if group == "primary" else 19 :]
        for part, scores in parts.items():
            ws = windows[-70:] if part == "recent" else windows
            keys = [
                k for k in g["groups"][group] if k != "北京" or part != "outside_bj"
            ]
            for a, r in scores.items():
                impacts = {"right": [], "wrong": [], "alert": []}
                loss = []
                path = []
                years = {}
                hits = saved = lost = covered = 0
                for w in ws:
                    total = []
                    t = w["origin"]
                    for k in keys:
                        f = w["cities"][k]["forecast_pct"]["A"]
                        y = labels[t, k]
                        predicted = moves.get(t, {}).get(k, {}).get(a, f)
                        assert bool(sign(predicted)) == bool(sign(f))
                        correct = sign(f) == sign(y)
                        after = sign(predicted) == sign(y)
                        hits += after
                        covered += int(sign(predicted) != 0)
                        saved += int(after and not correct)
                        lost += int(correct and not after)
                        years[t[:4]] = years.get(t[:4], 0) + int(after) - int(correct)
                        loss.append(abs(predicted - y))
                        d = loss[-1] - abs(f - y)
                        total.append(d)
                        if predicted != f:
                            impacts["right" if correct else "wrong"].append(d)
                            if "P" in alerts.get(t, {}).get(k, {}).get("actions", ""):
                                impacts["alert"].append(d)
                    path.append(fsum(total) / len(keys))
                assert (len(loss), hits, saved, lost, covered) == tuple(
                    r[x] for x in ("n", "hits", "saved", "lost", "coverage")
                )
                assert r["positive_years"] == sum(v > 0 for v in years.values())
                assert fsum(loss) / len(loss) == pytest.approx(r["mae"], abs=1e-10)
                assert r["changed"] == len(impacts["right"]) + len(impacts["wrong"])
                for key, v in impacts.items():
                    assert r[key] == pytest.approx([len(v), fsum(v)], abs=1e-9)
                if part == "all" and a != "A":
                    stress = r["stress"]
                    for width, ref in zip((12, 24), stress["bands"], strict=True):
                        assert blocks(path, width) == pytest.approx(ref, abs=1e-10)
                    assert max(
                        fsum(path[:i] + path[i + 12 :]) / (len(path) - 12)
                        for i in range(len(path) - 11)
                    ) == pytest.approx(stress["worst_drop_12"], abs=1e-10)
                    assert [
                        sum(path[i::6]) / len(path[i::6]) for i in range(6)
                    ] == pytest.approx(stress["phase"], abs=1e-10)
                    drops = []
                    for year in years:
                        retained = [
                            v
                            for w, v in zip(ws, path, strict=True)
                            if w["origin"][:4] != year
                        ]
                        drops.append(fsum(retained) / len(retained))
                    assert max(drops) == pytest.approx(
                        stress["worst_drop_year"], abs=1e-10
                    )


def verify(doc, rebuild):
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        alerts = fan(stage, g, dates, prices)
        moves = rebuild(stage, g, dates, prices)
        z = doc["publication_proxy"][stage]
        assert moves.keys() == z["rows"].keys()
        for t, rs in moves.items():
            assert rs.keys() == z["rows"][t].keys()
            for k, entry in rs.items():
                assert entry == pytest.approx(z["rows"][t][k], abs=1e-10)
        audit(z, g, labels, moves, alerts)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_paceband():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    verify(doc, paths)
