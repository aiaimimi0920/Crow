import pytest

from scripts.analysis.run_city_warning_echo import index, support


def group(n: int, v: int) -> dict:
    return {
        i: {
            "warning": {"side": -1} if i < n else None,
            "forecast_sign": {"N": 1 if i < v else 0},
        }
        for i in range(4)
    }


def test_one_panel_one_vote_ties_and_abstentions() -> None:
    a = group(4, 4)
    b = group(0, 2)
    s = support([a, b, b, b], -1)
    assert s["echoes"] == s["majorities"] == 1 and s["both"]
    s = support([a, group(0, 3), b, b], -1)
    assert s["isolated"] and not s["minority"] and not s["both"]
    assert not support([a, a, b, b], -1)["isolated"]
    assert support([a, a, b, b], 1)["echoes"] == 0
    with pytest.raises(ValueError, match="invalid reference"):
        support([a, b, b], -1)


def panel(city: str, day: str) -> dict:
    return {
        "initial": {
            "windows": [
                {
                    "origin": "2014-08-12",
                    "issued_on": day,
                    "reference_month": "2014-06",
                    "cities": {city: {}},
                }
            ]
        }
    }


def test_do_not_mix_issue_dates_or_reuse_city() -> None:
    a = panel("a", "2014-08-12")
    with pytest.raises(ValueError, match="duplicate"):
        index({"primary": a, "other": a})
    with pytest.raises(ValueError, match="clock"):
        index({"primary": a, "other": panel("b", "2014-08-13")})
