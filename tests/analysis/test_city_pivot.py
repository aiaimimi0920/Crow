"""Do not transfer aggregate gains to size groups without checking each horizon."""

from datetime import date

import pytest

from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from scripts.analysis.run_city_pivot import compare, improves, pivot, reconcile
from src.analysis.six_month.contracts import TRAIN_CITIES


@pytest.mark.parametrize(
    "base,x,expected",
    [(1, 100, 1), (0, 99, 0), (-2, 100.1, 1), (2, 99.9, -1), (-2, 99, -2)],
)
def test_one_month_alone(base, x, expected):
    assert pivot(base, x) == expected


def test_distinct_months_and_clocks():
    def release(month, x):
        return Bulletin(
            Release(
                date(2026, month, 1),
                date(2026, 12, 17),
                dict.fromkeys(TRAIN_CITIES, x),
                False,
            ),
            date(2026, month + 1, 16),
        )

    rows = [release(10, 99), release(11, 101)]
    w = {
        "origin": "2026-12-12",
        "last_observation": "2026-10",
        "revised_on": "2026-12-16",
        "target_month": "2027-06",
        "initial": dict.fromkeys(TRAIN_CITIES, 1),
        "revision": dict.fromkeys(TRAIN_CITIES, 2),
        "month_end": dict.fromkeys(TRAIN_CITIES, 2),
        "cities": {k: {"observed_pct": -3, "observed_sign": -1} for k in TRAIN_CITIES},
    }
    initial = compare(rows, [w], "initial", "publication_proxy")[0]
    rev = compare(rows, [w], "revision", "publication_proxy")[0]
    assert initial["cities"]["北京"]["forecast_pct"]["candidate"] == -0.5
    assert rev["cities"]["北京"]["forecast_pct"]["candidate"] == 2
    assert rev["issued_on"] == "2026-12-16" and rev["origin"] == initial["origin"]
    with pytest.raises(ValueError, match="future"):
        compare(rows, [w], "revision", "retrieval")
    with pytest.raises(ValueError, match="matched"):
        compare(rows, [{**w, "revision": None}], "revision", "retrieval")
    with pytest.raises(ValueError, match="window"):
        reconcile([initial], [{**rev, "status": "paired"}])


def test_does_not_trade_mae_or_coverage_for_hits():
    o = {
        "net": 1,
        "mae_delta_pp": -0.1,
        "initial": {"directional_n": 10, "balanced": 0.5},
        "candidate": {"directional_n": 10, "balanced": 0.5},
    }
    assert improves({"overall": o}, balanced=False)
    assert not improves({"overall": o}, balanced=True)
    o["mae_delta_pp"] = 0.01
    assert not improves({"overall": o}, balanced=False)
    o["mae_delta_pp"] = -0.1
    o["candidate"]["directional_n"] = 9
    assert not improves({"overall": o}, balanced=False)
