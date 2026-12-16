import pytest

from scripts.analysis.city_resale_fernpeer import fit, forecast, percentile


def test_rank_is_mirrored_and_excludes_self_not_non_turns():
    prices = {"a": 7, "b": 7, "c": 2, "d": 1}
    assert percentile("a", 1, prices, prices) == 1 / 6
    assert percentile("a", -1, prices, prices) == 5 / 6
    with pytest.raises(ValueError, match="no price peers"):
        percentile("b", 1, prices, ["b"])


def test_prequential_weight_counts_months_not_rows():
    right = [([0.0, 1.0], 1.0, (1, 0))] * 50
    wrong = [([0.0, 1.0], 1.0, (0, 0))]
    assert fit([right] * 11) is None
    assert fit([right, wrong] * 6) == [0.5, 0.0]
    assert fit([[([0.5, 0.5], 1, (0, 1))]] * 12) == [0.0, 1.0]


def test_matched_control_and_strict_ties():
    base = [[0.1, 0.2, 0.25], [0.4, 0.1, 0.75]]
    assert forecast(base, 1, None) == (None, "")
    assert forecast(base, 0.75, [0.5, 0.5])[1] == "D"
    assert forecast(base, 1, [0.5, 0.5])[1] == "PCD"
    assert forecast(base[::-1], 0, [1, 1])[1] == "B"
