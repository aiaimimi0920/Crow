"""Monthly turnover observations are keyed by table month, not publication date."""

from datetime import date

from scripts.analysis.city_resale_ninebreadth import book, flags, pair, timing
from scripts.analysis.city_resale_ninepulse import timing as exact


def test_distribution_preserves_ties_and_negative_gains():
    for i in range(9):
        rows = [(j < i, x) for j, x in enumerate([2, -1, -1, 1, 0, 3, -4, 2])]
        assert timing(rows) == exact(rows)
    assert timing([(j < 16, 0) for j in range(33)])["at_least"] == 1166803110


def test_common_majority_not_two_unrelated_majorities():
    first = dict(zip("abcde", [-1, -1, -1, 1, 1], strict=True))
    second = dict(zip("abcde", [1, 1, -1, -1, -1], strict=True))
    a = (date(2018, 1, 1), "2018-01-21", "2018-01-22", "a", first)
    b = (date(2018, 2, 1), "2018-02-02", "2018-02-03", "b", second)
    c = (date(2018, 2, 1), "2018-02-09", "2018-02-12", "c", first)
    assert not pair([a, b, c], "2018-02-12")["down"]
    assert pair([a, b, c], "2018-02-13")["down"]
    assert pair([a, b, c], "2018-03-20") is None


def test_table_month_and_zero_volume():
    r = dict.fromkeys(
        ("issued", "date", "linked", "modified", "created", "visible"), "2017-05-02"
    )
    r.update(
        id="a", month=4, status="candidate", rows={"city": [0, None, 0, None, -1000]}
    )
    row = book([r])[0]
    assert row[0] == date(2017, 4, 1) and not row[-1]
    assert flags(True, True, True) == "PBCD"
    assert flags(True, False, True) == "B"
    assert flags(True, True, False) == "C"
