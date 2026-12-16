from datetime import date

from scripts.analysis.city_resale_pathswap import compare, eligible, vote


def test_strict_settlement_and_price_month():
    t = date(2022, 1, 1)
    at = date(2022, 9, 12)
    months = [date(2022, i, 1) for i in range(2, 8)]
    cal = dict.fromkeys(months, (date(2022, 8, 15), {}))
    assert eligible(t, months[-1], at, cal) is None
    assert eligible(t, date(2022, 8, 1), at, cal) == months
    cal[months[0]] = (at, {})
    assert eligible(t, date(2022, 8, 1), at, cal) is None


def test_use_latest_before_checking_winner_and_count_abstentions():
    now = {"a": (-1, -5), "b": (-1, 4), "c": (-1, 2)}
    old = {"a": (-1, 8, -1), "b": (-1, -3, 1), "c": (-1, 0, 1)}
    new = {"a": (-1, 8, 1), "b": (-1, -3, -1)}
    z = compare(now, [("1", old), ("2", new)])
    assert z["a"] == {"actions": "", "ballots": [["b", "2", ""], ["c", "1", "PBC"]]}
    assert compare(now, [("1", old)])["a"]["actions"] == "PBC"
    assert vote(1, 1, -1, -1, 2, 1) == "PBC"
    assert vote(-1, -1, 1, -1, 2, 1) == "D"
    assert vote(-1, -1, 1, 0, -1, -1) == ""
