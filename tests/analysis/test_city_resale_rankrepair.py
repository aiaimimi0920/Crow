"""Guard against dropping a D-only event from the six-month stress calculation."""

from scripts.analysis.city_resale_rankrepair import drop_six


def test_with_no_positive_block():
    assert drop_six({}) == 0
    assert drop_six({"2019-04-12": -1}) == -1


def test_breaks_at_six_calendar_months():
    assert drop_six({"2018-12-12": 2, "2019-06-12": 3}) == 2
    assert drop_six({"2018-12-12": 2, "2019-05-12": 3}) == 0
    # A full block covering January must also include December or February.
    assert drop_six({"2018-12-12": -3, "2019-01-12": 2, "2019-02-12": -1}) == -3
