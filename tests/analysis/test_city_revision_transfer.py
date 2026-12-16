import pytest

from scripts.analysis.run_city_revision_transfer import combine


def test_local_weakness_needs_both_decline_and_deterioration() -> None:
    c = {"forecast_pct": {"N": 1.0, "M": -1.0, "I": -1.0}, "tallies": [0, 3, 4]}
    for pair in [(None, 999), (999, None), (1001, 1000), (998, 998), (997, 998)]:
        assert combine(c, [None, *pair])["forecast_pct"]["B"] == 1
    r = combine(c, [None, 999, 998])["forecast_pct"]
    assert r["B"] == r["W"] == -1 and r["A"] == 1 and r["H"] == 0.5
    learned = {**c, "tallies": [3, 3, 4]}
    assert combine(learned, [None, None, 1001])["forecast_pct"]["B"] == -1
    with pytest.raises(ValueError, match="inconsistent"):
        combine({**c, "tallies": [3, 2, 4]}, [1000] * 3)


def test_price_change_cannot_create_nonisolated_alert() -> None:
    c = {"forecast_pct": {"N": 1.0, "M": 1.0, "I": -1.0}, "tallies": [1, 2, 4]}
    assert combine(c, [1001, 1000, 990])["forecast_pct"]["B"] == 1
