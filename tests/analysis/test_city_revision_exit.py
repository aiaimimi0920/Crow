from datetime import date

import pytest

from scripts.analysis.city_calibration_panel import Calendar
from scripts.analysis.run_city_revision_exit import predict, window


def test_exit_requires_strict_middle_and_no_new_confirmation() -> None:
    peers = [1001] * 6 + [1000] * 7
    r = predict(-2, 1, [990, 1002, 1002, 999], peers)
    assert r["roll"] and r["forecast_pct"]["B"] == -2 and r["forecast_pct"]["H"] == -1
    assert (
        predict(-2, 1, [990, 1002, 1002, 999], [1001] * 7 + [999] * 6)["forecast_pct"][
            "B"
        ]
        == 1
    )
    for series in (
        [990, 1002, 1002, 1001],
        [990, 1000, 1000, 1000],
        [990, 1002, 1002, 995],
    ):
        assert not predict(-2, 1, series, peers)["roll"]
    assert predict(2, -1, [1010, 998, 998, 1000], peers)["forecast_pct"]["B"] == 2
    assert predict(0, -1, [1010, 998, 998, 1000], peers)["forecast_pct"]["B"] == -1
    with pytest.raises(ValueError, match="incomplete"):
        predict(-1, 1, [1000] * 3, peers)


def test_cannot_revise_on_initial_day() -> None:
    cal: Calendar = {date(2015, 2, 1): (date(2015, 3, 12), {})}
    with pytest.raises(ValueError, match="clock"):
        window(cal, cal, {"origin": "2015-03-12"}, {})
