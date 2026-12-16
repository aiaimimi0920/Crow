import pytest

from scripts.analysis.city_resale_flowveto import concentration, decide


def test_strict_veto_and_smallest_magnitude():
    f = {"D": -3, "N": -3, "P": 2, "Y": 1, "B": -3}
    q, tag = decide(f, [1, 1, -1, -1])
    assert tag == "mixed" and q["C"] == 2
    assert q["B"] == q["Y"] == q["H"] == 1 and q["R"] == -3
    q, tag = decide(f, [-1, -1, -1, 1])
    assert tag == "new" and q["Y"] == q["B"] == -3
    with pytest.raises(ValueError, match="three-vote"):
        decide(f, [1, 1, 1, 0])


def test_absent_report_not_a_split_vote():
    f = {"D": 1, "N": 1, "P": -2, "Y": -4, "B": 1}
    q, tag = decide(f, None)
    assert tag == "missing" and q["B"] == 1 and q["Y"] == -1
    q, tag = decide(f, [0, 0, 0, -1])
    assert tag == "mixed" and q["H"] == 1 and q["B"] == -1
    q, tag = decide({**f, "B": -2}, [-1, -1, -1, 1])
    assert tag == "old" and q["R"] == -1 and q["A"] == -2


def test_equal_month_weight_and_stable_removal():
    def row(t, n, y):
        c = {
            "forecast_sign": {"B": 1, "D": -1},
            "observed_sign": y,
            "forecast_pct": {"B": 1, "D": -1},
            "observed_pct": y,
        }
        return {"origin": t, "cities": dict.fromkeys(range(n), c)}

    z = concentration(
        [row("2021-10", 2, -1), row("2015-07", 1, 1), row("2014-05", 1, 1)], "B"
    )
    assert z["largest"] == ["2021-10", "2014-05"]
    assert z["mean_per_month"] == pytest.approx(1 / 3)
    assert z["without_known"]["net"] == z["without_largest"]["net"] == 1
