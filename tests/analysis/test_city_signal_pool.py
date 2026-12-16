import pytest

from scripts.analysis.run_city_signal_pool import ceiling, encode, support


def test_strict_release_local_exclusion_and_one_vote_per_month():
    rows = [
        ("2020-01-12", "2020-08-16", "乙", 1),
        ("2020-06-12", "2021-01-18", "乙", 1),
        ("2020-07-12", "2021-02-20", "甲", 1),
        ("2020-07-12", "2021-02-21", "乙", 1),
    ]
    assert not support(rows, "甲", "2021-02-21")["change"]
    assert support(rows, "甲", "2021-02-22")["change"]
    rows += [("2020-07-12", "2021-02-21", "丙", -1)]
    assert support(rows, "甲", "2021-02-22") == {
        "wins": 2,
        "losses": 0,
        "change": False,
    }


def test_code_order_and_baseline():
    pct = dict.fromkeys("UQTDZXBMN", -2)
    a: dict = {
        "forecast_pct": pct,
        "forecast_sign": dict.fromkeys(pct, -1),
        "observed_sign": 1,
        "observed_pct": 1,
    }
    b = {
        **a,
        "forecast_pct": {**pct, "B": 1},
        "forecast_sign": {**a["forecast_sign"], "B": 1},
    }
    assert encode([b] + [a] * 6 + [b]) == {
        "B": "10000001",
        "M": "10000",
        "N": "100" + "000" * 6 + "100",
    }
    with pytest.raises(ValueError, match="unpaired"):
        encode([b] + [a] * 6 + [{**a, "observed_pct": 2}])


def test_oracle_not_per_city_and_no_zero_trigger():
    def row(x, y, code):
        return (
            "2023-01-12",
            {"forecast_sign": {"X": x}, "observed_sign": y, "codes": {"B": code}},
        )

    g = ceiling(
        [row(-1, 1, "0"), row(-1, 1, "1"), row(-1, -1, "1"), row(1, -1, "1")], "B"
    )
    assert g["ceiling"] == 1 and g["codes"] == 2
    assert g["touched"] == {1: 1, -1: 1} and g["missed"] == {1: 2, -1: 1}
    assert g["without_year"] == {"2023": 0}
