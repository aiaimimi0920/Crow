from math import fsum

import pytest

from scripts.analysis.city_resale_oddsanchor import decide, shift, shortlist, sigmoid


def test_anchor_preserves_expected_mass_not_number_after_threshold():
    scores = [-0.1, -0.1, 0.2]
    a = shift(scores, 1, 0.5)
    assert fsum(sigmoid(x + a) for x in scores) == pytest.approx(3 * 1.5 / 4)
    assert max(scores) + a < 0
    assert shift([v + 10 for v in scores], 1, 0.5) == pytest.approx(a - 10)
    assert shift(scores, 0, 0) is None
    assert shift(scores, 3, 0) is None


def test_arms_and_ties_without_labels():
    z = decide({"a": (2, 2), "b": (-2, -2)}, {"a": -1, "b": 1})
    assert z["a"][0]["A"] and not z["a"][0]["L"]
    assert z["b"][0]["L"] and not z["b"][0]["A"]
    tie = decide({"a": (5, 5), "b": (5, 5)}, {"a": -1, "b": 1})
    assert all(not flags["B"] for flags, _ in tie.values())
    assert sigmoid(2000) == 1 and not sigmoid(-2000)


def test_tied_best_scores_split_one_unit_per_group():
    def cell(y, v, d):
        return {"anchor": ["g", v], "forecast_pct": {"D": d}, "observed_sign": y}

    cs = [cell(1, 1, -1), cell(-1, 1 + 1e-10, -0.1), cell(-1, 0, -0.5)]
    report = shortlist({("t", "g"): cs})
    assert report["mixed"] == 1
    assert report["totals"] == [0.5, 0, 1 / 3]
