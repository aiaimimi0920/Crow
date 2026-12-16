import csv

from scripts.analysis.run_city_reserve_pulse import CSV, policy, signal


def test_count_decisions_not_tranches_or_replacements() -> None:
    rows = list(csv.DictReader(CSV.read_text(encoding="utf-8").splitlines()))
    x = policy(rows, "2019-01", "2019-02-12")
    assert x["days"] == ["2019-01-25"] and x["bp"] == 100 and x["all_count"] == 2
    assert policy(rows, "2019-01", "2019-01-20")["bp"] == 0
    assert policy(rows, "2019-07", "2019-08-12")["days"] == []
    assert policy(rows, "2012-02", "2012-02-24")["bp"] == 50
    assert policy(rows, "2012-01", "2012-04-12")["bp"] == 50


def test_relative_improvement_needs_two_increases_and_amount() -> None:
    rows = list(csv.DictReader(CSV.read_text(encoding="utf-8").splitlines()))
    c = {"forecast_sign": {"N": -1}, "warning": {"votes": [[9, 1], [9, 2], [8, 2]]}}
    r = signal(c, policy(rows, "2012-02", "2012-03-19"))
    assert r and r["both"]
    a = signal(c, policy(rows, "2023-03", "2023-04-17"))
    assert a and a["twice"] and not a["both"]
    b = signal({**c, "warning": {"votes": [[8, 1], [9, 2], [8, 2]]}}, r["policy"])
    assert b and not b["trend"]
    assert signal({**c, "forecast_sign": {"N": 1}}, r["policy"]) is None
