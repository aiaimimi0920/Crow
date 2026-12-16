import pytest

from scripts.analysis.city_resale_lagpeak import decisions, evidence
from scripts.analysis.run_city_resale_lagpeak import opportunity


def samples():
    return [{"x": 999, "a": 1002, "b": 1003, "c": z} for z in (1002, 1000, 998)]


def test_leave_self_out_and_require_both_monthly_declines():
    rows = samples()
    proof = evidence(rows, rows[0], "x")
    assert proof["net"] == [3, 2, 1] and proof["up"] == [3, 2, 2]
    assert proof["n"] == 3 and decisions(proof) == "PABCDEW"
    assert decisions({**proof, "net": [2, 2, 1]}) == "B"


def test_one_tick_does_not_clear_half_grid():
    rows = samples()
    rows[0]["x"] = 1001
    proof = evidence(rows, rows[0], "x")
    assert proof["strict"][0] == 1 and proof["near"][0] == 3
    assert "E" in decisions(proof) and "P" not in decisions(proof)


def test_quarter_is_not_last_month():
    rows = samples()
    rows[0]["x"] = 1050
    proof = evidence(rows, rows[0], "x")
    assert proof["near"][0] == 0 and proof["quarter"] == 0
    assert decisions(proof) == "CD"


def test_ties_and_ineligible():
    rows = samples()
    assert decisions(None) == ""
    proof = evidence(rows, rows[0], "x")
    assert decisions({**proof, "up": [3, 2, 1]}) == "A"
    assert decisions({**proof, "n": 4}) == ""
    with pytest.raises(ValueError):
        evidence(rows, ["x"], "x")


def sample(sign, chosen):
    f = {"D": -1, "J": 1, "P": -1 if chosen else 1, "W": 1}
    return {
        "forecast_pct": f,
        "forecast_sign": f,
        "observed_pct": sign,
        "observed_sign": sign,
    }


def test_expected_is_conditional_on_month():
    seq = [
        {
            "origin": "2019-01-12",
            "cities": {"a": sample(-1, True), "b": sample(1, False)},
        },
        {
            "origin": "2019-02-12",
            "cities": {"a": sample(-1, False), "b": sample(-1, False)},
        },
    ]
    z = opportunity(seq)
    assert z["all"]["P"]["net"] == 1 and z["all"]["P"]["expected"] == 0
    assert z["2019"]["ceiling"] == 3 and z["ceiling_two_months"] == 0


def test_ceiling_remove_two_shocks_on_full_timeline():
    seq = [
        {"origin": str(i), "cities": {"a": sample(-1 if i % 6 == 0 else 1, False)}}
        for i in range(13)
    ]
    assert opportunity(seq)["ceiling_two_months"] == 1


def test_outside_month_is_not_a_valid_selection():
    c = sample(-1, True)
    c["forecast_sign"]["D"] = 1
    with pytest.raises(ValueError):
        opportunity([{"origin": "2019-02-12", "cities": {"a": c}}])
