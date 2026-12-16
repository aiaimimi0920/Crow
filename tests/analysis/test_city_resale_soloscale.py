import pytest

from scripts.analysis.city_resale_soloscale import decide, groups


@pytest.mark.parametrize("s", [-1, 1])
def test_one_amplification_not_one_forecast(s):
    f = {"N": s, "D": s, "A": s, "C": 2 * s}
    p = decide(f, 1, 1)
    assert p["B"] == p["Y"] == -s / 2 and p["R"] == s and p["H"] == 2 * s
    assert decide(f, 1, 0)["H"] == -s / 2
    assert decide(f, 1, 3)["B"] == 2 * s
    assert decide(f, 2, 1)["P"] == -s / 2
    assert decide(f, 2, 1)["B"] == 2 * s


def test_equal_month_and_drop_do_not_redo_the_selection():
    def case(y):
        return {
            "coincidence": "few:0:1",
            "observed_pct": y,
            "observed_sign": y,
            "forecast_pct": {"A": 1, "B": 2, "C": 2, "U": 1},
            "forecast_sign": {"A": 1, "B": 1, "C": 1},
        }

    rows = [
        {"origin": "2024-01", "cities": {"a": case(1), "b": case(1)}},
        {"origin": "2024-02", "cities": {"a": case(-1)}},
    ]
    q = groups(rows)["few:0:1"]
    assert q["net"] == -1 and q["equal_month"] == 0
    assert "selected" not in groups(rows, drop={"b"})
