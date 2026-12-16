from collections import Counter

from scripts.analysis.city_resale_fundcells import audit, keys, stable, state, upper


def test_absolute_and_relative():
    assert state([-10, -12, -15, -23]) == [-1, -1, 1]
    assert state([10, 12, 15, 23]) == [1, 1, -1]
    assert state([-2, 0, -1, 1]) == [0, 0, 0]
    assert state(None) is None


def test_keys_preserve_direction_and_missingness():
    assert keys(-1, True, [-1, -1, 1]) == {
        "P": "---+",
        "A": "---",
        "B": "-+",
        "C": "-",
        "D": "---+",
    }
    assert keys(1, False, [0, 0, 0]) == {"D": "+000"}
    assert keys(0, True, [1, 1, 1]) == keys(1, True, None) == {}


def test_equal_net_is_not_evidence():
    assert not stable({"2014": 32})
    assert not stable({"2013": -3, "2014": 32, "2017": 3})
    assert stable({"2013": -3, "2014": 32, "2017": 4})


def test_reselect_after_deletion():
    years = ["2014", "2015", "2016"]
    tab = {"x": {"2014": 8, "2015": -2}, "y": {"2015": 4, "2016": 1}}
    assert upper(tab, years) == {"net": 11, "years": ("2014", "2015"), "after_years": 1}


def test_shared_release_distinct_origins():
    c = {
        "keys": {"P": "----"},
        "flags": "P",
        "observed_sign": 1,
        "forecast_sign": {"J": -1},
    }
    rows: list[dict] = [
        {"origin": t, "plans": {"report": "2020-12"}, "cities": {"k": c}}
        for t in ("2021-01", "2021-02")
    ]
    rows.append(
        {
            "origin": "2022-01",
            "plans": {"report": None},
            "cities": {"k": {**c, "keys": {}, "flags": ""}},
        }
    )
    q = audit(rows, ["k"])
    assert q["exposures"]["----"] == Counter({"2020-12": 2})
    assert q["annual"]["----"] == {"2021": 2} and q["drop_known"] == 0
