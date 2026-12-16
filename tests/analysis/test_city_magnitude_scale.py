from datetime import date

import pytest

from scripts.analysis.run_city_magnitude_scale import decide, history


@pytest.mark.parametrize("s", [-1, 1])
def test_confirmation_needs_four_months_total_return_and_nine_peers(s):
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2 * s)}
    ticks = [1000 + s] * 4 + [1000, 1000]
    votes = [s] * 9 + [-s] * 7
    full = decide(c, ticks, votes)
    assert full["forecast_pct"]["B"] == 3 * s and full["forecast_pct"]["X"] == 4 * s
    assert set(full["forecast_sign"].values()) == {s}
    for fail in (ticks[:3] + [1000] * 3, ticks[:5] + [1000 - 10 * s]):
        local = decide(c, fail, votes)["forecast_pct"]
        assert local["B"] == 2 * s and local["N"] == 3 * s
    tie = decide(c, ticks, [0] + votes[1:])["forecast_pct"]
    assert tie["B"] == 2 * s and tie["M"] == 3 * s


def test_no_scale_without_prices_or_direction():
    for z in (0, 1):
        p = decide({"forecast_pct": dict.fromkeys("UQTDZ", z)}, [], [])
        assert set(p["forecast_pct"].values()) == {z}
    m = date(2023, 1, 1)
    with pytest.raises(ValueError, match="unavailable"):
        history({m: (date(2023, 2, 16), {"a": 100.1})}, m, date(2023, 2, 12), "a")
