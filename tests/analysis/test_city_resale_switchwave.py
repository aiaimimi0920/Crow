import pytest

from scripts.analysis.city_resale_switchwave import breadth, decide, stress, switches

F = {"A": 1, "B": 1, "R": 1, "P": -0.5}


def test_current_and_past_exclude_same_city_and_flat_is_not_a_switch():
    now = switches({"x": -1, "a": -1, "b": 0}, {"x": 1, "a": 1, "b": 1})
    prior = [{"x": 1, "a": 0, "b": -1}] * 12
    assert breadth("x", now, prior) == [1, 0, 2]
    assert breadth("a", now, prior) == [1, 1, 2]
    with pytest.raises(ValueError, match="not a switch"):
        breadth("b", now, prior)
    with pytest.raises(ValueError, match="different historical"):
        breadth("a", now, prior[:-1] + [{"x": 0, "a": 1}])


def test_tie_is_not_record_and_year_is_required():
    for peak in (None, 2, 3):
        q = decide(F, [2, peak, 8])
        assert q["B"] == q["T"] == 1 and q["Y"] == q["L"] == -0.5
    assert decide(F, [2, 1, 9])["B"] == -0.5
    assert decide(F, [2, 1, 9])["T"] == 1
    assert decide(F, [2, 0, 9])["T"] == -0.5


def test_reverse_routing_cannot_activate_a_cold_row():
    f = decide(dict(F, B=-0.5), None)
    assert f["C"] == -0.5 and f["B"] == f["Y"] == 1


def test_stress_counts_months_not_cities():
    def row(t, signs):
        return {
            "origin": t,
            "cities": {
                k: {"forecast_sign": {"B": 1, "A": -1}, "observed_sign": s}
                for k, s in enumerate(signs)
            },
        }

    x = stress([row("2023-03-12", [1, 1, 1]), row("2023-05-12", [-1])], "A")
    assert x["months"] == 2 and x["equal_month"] == 0 and x["net"] == 2
    assert x["drop_origin"] == x["outside"] == -1
