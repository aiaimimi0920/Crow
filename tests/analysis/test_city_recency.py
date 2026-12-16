from datetime import date

import pytest

from scripts.analysis.city_recency import estimate, project, replicated, size
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def test_constant_monthly_change_has_same_amplitude():
    for x in (100, 99.9, 102.1):
        assert estimate([x] * 3) == pytest.approx(100 * ((x / 100) ** 3 - 1))
    with pytest.raises(ValueError):
        estimate([99, 98])


def test_newer_weights_can_reverse_but_do_not_force_latest():
    assert estimate([98, 100, 101]) > 0
    assert estimate([101, 100, 98]) < 0
    assert estimate([102, 101, 99.9]) > 0


def example():
    first = date(2017, 1, 1)
    source = {
        add_months(first, i): (
            add_months(first, i + 1).replace(day=18),
            dict.fromkeys(TRAIN_CITIES, index),
        )
        for i, index in enumerate(
            [98, 100, 101, 100, 100, 101, 100, 100, 100, 100, 100]
        )
    }
    calls = {"initial": -1.02, "pivot": 0.51, "candidate": -1.02}
    cell = {"forecast_pct": calls, "observed_pct": 1, "observed_sign": 1}
    w = {
        "origin": "2017-05-12",
        "issued_on": "2017-05-12",
        "last_observation": "2017-03",
        "target_month": "2017-11",
        "cities": {k: cell.copy() for k in TRAIN_CITIES},
    }
    return source, w


def test_uses_three_months_only_separates_truth_and_frozen_forecast():
    cal, w = example()
    first = project(cal, w, band=True)
    assert replicated(size([first]))
    assert first["cities"]["北京"]["forecast_pct"]["sync"] == -1.02
    for m in list(cal):
        if m.month > 3:
            del cal[m]
    with pytest.raises(ValueError, match="forward"):
        project(cal, w, band=True, forward=True)
    for c in w["cities"].values():
        del c["observed_pct"], c["observed_sign"]
    second = project(cal, w, band=True, forward=True)
    assert (
        second["cities"]["北京"]["forecast_pct"]
        == first["cities"]["北京"]["forecast_pct"]
    )
    assert w["cities"]["北京"]["forecast_pct"]["candidate"] == -1.02


@pytest.mark.parametrize(
    "error", ["late", "wrong_month", "wrong_target", "label", "changed_base", "update"]
)
def test_reject_changed_ledger(error):
    cal, w = example()
    if error == "late":
        cal[date(2017, 2, 1)] = (date(2017, 5, 13), dict.fromkeys(TRAIN_CITIES, 100))
    elif error == "wrong_month":
        w["last_observation"] = "2017-04"
    elif error == "wrong_target":
        w["target_month"] = "2017-12"
    elif error == "label":
        w["cities"]["北京"]["observed_pct"] = 2
    elif error == "changed_base":
        w["cities"]["北京"]["forecast_pct"]["initial"] = -1
    else:
        w.update(issued_on="2017-05-19", last_observation="2017-04")
    with pytest.raises(ValueError):
        project(cal, w, band=True)
