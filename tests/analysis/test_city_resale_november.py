import pytest

from scripts.analysis.city_resale_november import call, forecast, select, target


def test_reject_holdout_and_ambiguous():
    names = [str(i) for i in range(68)]
    with pytest.raises(ValueError, match="frozen"):
        select([], 4, names[:-1] + ["上海"])
    with pytest.raises(ValueError, match="duplicate"):
        select([["0", "100.0", "0", "100.0"]], 2, names)
    with pytest.raises(ValueError, match="missing"):
        select([], 4, names)


def test_later_observation_cannot_change_call():
    panel = {f"2026-{i:02}": {"北京": 998} for i in range(1, 8)}
    days = {m: m + "-15" for m in panel}
    a = forecast(panel, days, "2026-07-12", "2026-06")
    panel["2026-07"]["北京"] = 1200
    assert a == forecast(panel, days, "2026-07-12", "2026-06")
    with pytest.raises(ValueError, match="last visible"):
        forecast(panel, days, "2026-07-15", "2026-06")


def test_first_negative_month_can_reverse_the_control_only():
    c = call([999, 1010, 1010, 1010, 1010, 1010])
    f = c["forecast_pct"]
    assert f["U"] > 0 and f["V"] == -f["U"] / 2
    assert c["forecast_sign"] == {"U": 1, "H": 1, "V": -1}


def test_horizon_and_tick_warning():
    with pytest.raises(ValueError, match="incomplete"):
        target([1000] * 5)
    assert target([1000] * 6) == {
        "observed_pct": 0,
        "observed_sign": 0,
        "sensitive": True,
    }
    assert not target([998] * 6)["sensitive"]
