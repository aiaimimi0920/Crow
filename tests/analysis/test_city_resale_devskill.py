from datetime import date

from scripts.analysis.city_resale_devskill import independent, learn, unique


def test_overlaps_and_exact_six_month_boundary():
    v = independent(
        [[m + "-12", 1, [1]] for m in ("2019-01", "2019-06", "2019-07", "2020-01")]
    )
    assert v["months"] == ["2019-01-12", "2019-07-12", "2020-01-12"]
    assert v["episodes"] == [["2019-02", "2020-01"], ["2020-02", "2020-07"]]
    assert unique({"a": 1, "b": 1}) is None


def test_training_rejects_current_print_and_same_day_settlement():
    prior = [
        ("2019-01-12", "a"),
        ("2019-02-12", "x"),
        ("2019-03-12", "x"),
        ("2019-08-12", "x"),
    ]
    cal = {date(2019, m, 1): (date(2019, 9, 15), {"x": 1001}) for m in range(3, 9)}
    assert not learn(prior, {"a"}, "2019-08", "2019-10-12", {})
    assert not learn(prior, {"a"}, "2019-09", "2019-09-15", cal)
    assert learn(prior, {"a"}, "2019-09", "2019-09-16", cal) == [
        ["2019-02-12", "x", "2019-09-15", 1]
    ]
