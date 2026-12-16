from datetime import date

import pytest

from scripts.analysis.city_resale_bandtrap import (
    Study,
    decide,
    first,
    gap_open,
    latest,
    signal,
)


def test_early_primary_window_has_every_control_and_no_action():
    model = Study({})
    calls = dict.fromkeys(model.ARMS, -1)
    assert set(calls) == {k for pair in model.PAIRS for k in pair.split("-")}
    cell = {"forecast_sign": calls, "observed_sign": 1}
    out = model.audit([{"origin": "2011-10-12", "cities": {"北京": cell}}])
    assert out["events"] == [] and out["spaced"]["A"]["n"] == 0


def test_strict_cumulative_path_with_one_sided_rounding():
    assert not gap_open([[1000]], 1)
    assert gap_open([[999, 1000, 1000]], 1)
    assert not gap_open([[999, 1000, 1000]], 1, True)
    assert gap_open([[1003, 1000]], -1, True)
    assert not gap_open([[999], [1001]], 1)


def test_latest_record_overrides_older_without_direction_selection():
    def row(i, s):
        return (
            date(2020, i, 1),
            {"甲": [(-s, 2)] + [(s, 2)] * 3},
            {"甲": {"N": 1, "A": 1}},
        )

    history = [row(1, 1), row(2, -1), row(3, 0)]
    assert latest(history, "甲", False)[1:3] == (1, -1)
    assert latest(history, "甲", True)[1:3] == (1, 1)
    assert latest([*history, row(4, 0), row(5, 0)], "甲", False) is None
    assert latest([*history, (date(2020, 4, 1), {}, {})], "甲", False) is None


def test_strict_previous_direction_and_separate_whole_market():
    item = {
        "side": 1,
        "previous": {"A": -1, "N": 1},
        "open": True,
        "before": True,
        "robust": False,
        "age": 1,
    }
    f = decide(2, 1, item, None)
    assert f["B"] == f["H"] == f["G"] == f["L"] == -1
    assert f["D"] == f["R"] == f["C"] == 2
    assert f["P"] == 1
    assert decide(2, 1, None, item)["D"] == -1
    assert decide(2, 1, dict(item, open=False), None)["B"] == 2
    assert set(decide(0, 0, item, item).values()) == {0}
    assert decide(-2, -1, item, None)["B"] == -2


def test_unpublished_path_and_first_record():
    m = date(2022, 1, 1)
    history = [(m, {"甲": [(1, 2)] * 4}, {"甲": {"A": -1, "N": -1}})]
    cal = {date(2021, i, 1): {"public_by_day": "2022-01-15"} for i in range(1, 13)}
    cal[m] = {"public_by_day": "2022-02-20"}
    with pytest.raises(ValueError, match="unavailable"):
        signal(history, "甲", False, cal, {}, "2022-02-19")
    e = {"h": "2022-01", "city": "甲", "issued": "2022-02-20", "gain": 1}
    assert first([dict(e, issued="2022-03-12", gain=-1), e]) == {"n": 1, "net": 1}
