from datetime import date

import pytest

from scripts.analysis.city_path_match import CITIES
from scripts.analysis.city_path_residual import (
    History,
    decide,
    diagnostics,
    excess,
    project,
)
from src.analysis.six_month.contracts import add_months


def fixture():
    ref, local = {}, {}
    for i in range(55):
        month = add_months(date(2014, 1, 1), i)
        released = add_months(month, 1).replace(day=16)
        ref[month] = released, {k: 100.1 if k == CITIES[0] else 100.2 for k in CITIES}
        local[month] = released, {"武汉": 99.9}
    votes = [
        {
            "origin": str(add_months(date(2014, 1, 1), 6 * i))[:7],
            "city": CITIES[0],
            "side": 1,
        }
        for i in range(6)
    ]
    old = {
        "matches": {"B": votes},
        "forecast_pct": {"U": -2, "F": -2, "A": -2, "Q": -2, "B": 1},
    }
    w = {
        "origin": "2018-01-12",
        "reference_month": "2017-11",
        "issued_on": "2018-01-12",
        "target_month": "2018-07",
        "cities": {"武汉": old},
    }
    return ref, local, w


def test_leave_out_median_and_invariance_to_common_shock():
    values = {k: float(i) for i, k in enumerate(CITIES)}
    assert excess(values, CITIES[0]) == -8
    assert excess({k: v + 23 for k, v in values.items()}, CITIES[0]) == -8


def test_same_six_matches_without_market_rally():
    ref, cal, w = fixture()
    call = project(cal, History(ref), "initial", w)
    c = call["cities"]["武汉"]
    assert c["forecast_pct"] == {
        "U": -2,
        "F": -2,
        "A": -2,
        "Q": -2,
        "B": -2,
        "T": 1,
        "S": 1,
        "M": -2,
        "N": -2,
    }
    assert call["market_pct"] == pytest.approx(100 * (1.002**3 - 1))
    assert c["historical_excess_pp"] == pytest.approx([100 * (1.001**6 - 1.002**6)] * 6)
    for m in ref:
        if m >= date(2017, 12, 1):
            ref[m] = ref[m][0], dict.fromkeys(CITIES, 80)
            cal[m] = cal[m][0], {"武汉": 120}
    assert project(cal, History(ref), "initial", w) == call


def test_five_strict_votes_and_flat():
    _, _, w = fixture()
    old = w["cities"]["武汉"]
    assert decide(old, 1, -1, [0.0] * 4 + [-1.0, -1.0])["forecast_pct"]["B"] == -2
    assert decide(old, 1, -1, [0.0] * 5 + [-1.0])["forecast_pct"]["B"] == 1
    old["forecast_pct"] = dict.fromkeys("UFAQB", 0)
    assert not any(decide(old, 1, 1, [1] * 6)["forecast_sign"].values())


def test_no_short_panel_for_any_control():
    ref, cal, w = fixture()
    old = w["cities"]["武汉"]
    old["matches"]["B"].pop()
    old["forecast_pct"]["B"] = -2
    call = project(cal, History(ref), "initial", w)
    assert set(call["cities"]["武汉"]["forecast_pct"].values()) == {-2}
    assert diagnostics([call])["relative"]["matched"]["mae_pp"] is None


@pytest.mark.parametrize(
    "error",
    [
        "overlapping match",
        "immature",
        "unpublished reference",
        "unpublished current",
        "changed historical",
        "unmatched raw",
    ],
)
def test_fail_closed_on_misalignment(error):
    ref, cal, w = fixture()
    old = w["cities"]["武汉"]
    v = old["matches"]["B"]
    if error == "overlapping match":
        v[1]["origin"] = "2014-06"
    if error == "immature":
        v[-1]["origin"] = "2017-05"
    if error.startswith("unpublished"):
        m = date(2014, 3, 1) if "reference" in error else date(2017, 10, 1)
        ref[m] = date(2018, 1, 13), ref[m][1]
    if error == "changed historical":
        v[0]["side"] = -1
    if error == "unmatched raw":
        old["forecast_pct"]["B"] = -2
    with pytest.raises(ValueError, match=error):
        project(cal, History(ref), "initial", w)


def test_scoring_market_is_not_an_input():
    ref, cal, w = fixture()
    call = project(cal, History(ref), "initial", w)
    c = call["cities"]["武汉"]
    c.update(observed_pct=-1, observed_sign=-1)
    report = diagnostics([{**call, "observed_market_pct": 1}])
    assert report["n"] == report["by_market"]["correct"]["n"] == 1
    assert report["relative"]["matched"]["hits"] == 1
    assert report["relative"]["zero"]["mae_pp"] == 2
