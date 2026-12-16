import pytest

from scripts.analysis.run_city_one_sided_market import decide


@pytest.mark.parametrize("side", [-1, 1])
def test_symmetric_state_recent_exception_and_volume_precedence(side):
    f = dict.fromkeys("UQTDB", side * 2)
    ticks = [1000 - 5 * side] * 17
    assert decide(f, ticks)["forecast_pct"]["B"] == -side
    assert decide(f, [])["forecast_pct"]["B"] == side * 2
    with pytest.raises(ValueError, match="incomplete"):
        decide(f, ticks[1:])
    ticks[-2:] = [1000 + side] * 2
    pct = decide(f, ticks)["forecast_pct"]
    assert pct["M"] == -side and pct["B"] == side * 2
    ticks[-2] = 1000
    assert decide(f, ticks)["forecast_pct"]["B"] == -side
    f["B"] = -side
    pct = decide(f, [1000] * 17)["forecast_pct"]
    assert pct["B"] == -side and pct["N"] == side * 2


def test_two_separated_windows_are_not_twelve_consecutive_windows():
    ticks = [1000] * 5 + [999] * 12
    ticks[5] = 1000
    c = decide(dict.fromkeys("UQTDB", 2), ticks)
    assert c["state"] == 0 and c["forecast_pct"]["B"] == 2
    assert c["forecast_pct"]["X"] == -1
