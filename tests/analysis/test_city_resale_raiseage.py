import pytest

from scripts.analysis.city_resale_raiseage import (
    benchmark,
    by_age,
    feasible,
    predict,
    replay,
    sweep,
    upgrades,
)


def row(month, n, l, y=1):
    return {
        "origin": f"2025-{month:02d}-12",
        "issued_on": f"2025-{month:02d}-12",
        "reference_month": f"2025-{month - 2:02d}",
        "cities": {
            "甲": {
                "forecast_pct": {"N": n, "L": l},
                "observed_pct": y,
                "observed_sign": y,
            }
        },
    }


def test_left_censor_survives_until_break():
    seq = replay([row(3, -1, 1), row(4, -2, 2), row(5, 0, 0), row(6, -1, 1)], 2, [])
    assert [w["cities"]["甲"]["age"] for w in seq] == [None, None, 0, 1]
    assert len(upgrades(seq)) == 1
    assert seq[3]["cities"]["甲"]["forecast_sign"]["F"] == 1


def test_uses_raw_previous_call_and_separate_attribution():
    seq = replay(
        [row(3, -1, -2), row(4, -3, 1), row(5, -4, 1), row(6, -5, 2)],
        2,
        [{"city": "甲", "origin": "2025-04-12", "flags": "LX"}],
    )
    a, b, c = [w["cities"]["甲"]["forecast_pct"] for w in seq[1:]]
    assert a["P"] == a["F"] == a["B"] == -3 and a["O"] == 1 and a["W"] == -2
    assert b["P"] == b["W"] == 1 and b["T"] == -4 and c["T"] == 2


def test_switches_and_already_positive():
    a = predict(2, 2, None, False)
    b = predict(-2, 1, a, False)
    assert b["forecast_pct"]["H"] == b["forecast_pct"]["O"] == -2
    c = predict(3, -1, b, False)
    assert (
        c["forecast_pct"]["D"] == c["forecast_pct"]["S"] == 3
        and c["forecast_pct"]["P"] == -1
    )
    assert predict(-2, 1, c, False)["age"] == 1


def test_missing_month_and_not_yet_issued():
    with pytest.raises(ValueError, match="unavailable"):
        replay([row(3, -1, -1), row(5, -1, 1)], 2, [])
    with pytest.raises(ValueError, match="unavailable"):
        replay([{**row(3, -1, -1), "issued_on": "2025-04-12"}, row(4, -1, 1)], 2, [])


def test_targets_do_not_change_predictions():
    rows = [row(3, 1, 1), row(4, -2, 1)]
    left = replay(rows, 2, [])
    right = replay([row(3, 1, 1, -1), row(4, -2, 1, -1), row(5, 1, 1)], 2, [])
    assert (
        left[1]["cities"]["甲"]["forecast_pct"]
        == right[1]["cities"]["甲"]["forecast_pct"]
    )


def test_curve_and_uniform_within_each_city():
    seq = replay([row(3, 1, 1), row(4, -1, 1, -1), row(5, -1, 1), row(6, -1, 1)], 2, [])
    ev = upgrades(seq)
    assert by_age(ev)["3+"]["L"] == 1
    curve = sweep(ev, 4, 3)
    assert [x["net"] for x in curve] == [0, 1, 0, -1]
    assert curve[1]["mae_delta_pp"] == -0.5
    assert feasible([curve, curve]) == {1}
    assert benchmark(ev + [("t", "乙", ev[0][2])]) == pytest.approx(2 / 3)


def test_wrong_attribution_and_clock_rejected():
    with pytest.raises(ValueError, match="missing B"):
        replay(
            [row(3, 1, 1)], 2, [{"city": "乙", "origin": "2025-03-12", "flags": "L"}]
        )
    with pytest.raises(ValueError, match="clock"):
        replay([row(3, 1, 1)], 1, [])
    with pytest.raises(ValueError, match="coverage"):
        predict(0, 1, None, False)
