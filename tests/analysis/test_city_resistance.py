from datetime import date

import pytest

from scripts.analysis.run_city_resistance import BANDS, decide, project, support

M = date(2020, 6, 1)
AT = date(2020, 8, 12)
OLD = {**dict.fromkeys("UFAQ", -2.0), "B": 1.0}


def series(*values):
    return {
        date(2020, i, 1): (date(2020, i + 1, 15), {"甲": v})
        for i, v in enumerate(values, 1)
    }


@pytest.mark.parametrize("d", [-1, 1])
def test_symmetric_acceleration_with_flat_latest(d):
    def evidence(last):
        cal = series(*[100 + d * x for x in (-2, -2, -2, -1, -1, last)])
        return support(cal, "甲", M, AT, d)

    assert evidence(0)["supports"] and not evidence(0)["aligned"]
    assert evidence(-1)["improving"] and not evidence(-1)["supports"]
    flat = support(series(*([100] * 6)), "甲", M, AT, d)
    assert flat is not None and not flat["supports"]


def fixture():
    aligned = series(102, 102, 102, 101, 101, 99)
    turning = series(98, 98, 98, 99, 99, 100)
    resistant = series(*([99] * 6))
    return resistant, dict(zip(BANDS, [aligned, turning, resistant], strict=True))


def test_two_different_reasons_for_local_support_and_no_target():
    panel = fixture()
    w = {
        "origin": "2020-08-12",
        "reference_month": "2020-06",
        "issued_on": str(AT),
        "target_month": "2021-02",
        "R": 1,
        "cities": {"甲": {"forecast_pct": OLD}},
    }
    got = project(panel, "initial", w)["cities"]["甲"]
    assert got["forecast_pct"] == {**OLD, "S": -2, "T": 1, "M": -2, "N": -2}
    with pytest.raises(ValueError, match="misaligned"):
        project(panel, "initial", {**w, "reference_month": "2020-07"})


@pytest.mark.parametrize("gap", ["absent", "late", "no_trade"])
def test_any_missing_input_preserves_q_but_not_unrestricted_control(gap):
    panel = fixture()
    last = panel[1][BANDS[-1]]
    first = date(2020, 1, 1)
    if gap == "absent":
        del last[first]
    elif gap == "late":
        last[first] = (date(2020, 8, 13), {"甲": 99})
    else:
        last[first] = (AT, {})
    c = decide(panel, "甲", M, AT, OLD)
    assert c["evidence"] is None
    assert c["forecast_pct"] == {**dict.fromkeys("UFAQBSMN", -2), "T": 1}


def test_no_proposal_does_not_inspect_bands():
    assert decide(({}, {}), "甲", M, AT, dict.fromkeys("UFAQB", 0))[
        "forecast_pct"
    ] == dict.fromkeys("UFAQBTSMN", 0)
    with pytest.raises(ValueError, match="unexpected"):
        decide(({}, {}), "甲", M, AT, {**OLD, "B": 2})
