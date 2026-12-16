"""The active warning is not a forecast and cannot renew itself."""

from datetime import date

from scripts.analysis.city_resale_alarmspan import alarms, remaining


def m(i):
    return date(2024, i, 1)


def test_same_month_expiry_and_no_feedback():
    past = [(m(4), 1), (m(3), 1)]
    assert remaining(past, 0, m(4), -1, 2) == ["2024-04", 1, 1]
    stale = [(m(5), 0), *past]
    assert remaining(stale, 0, m(4), -1, 2) == ["2024-04", 2, 1]
    assert remaining(stale, 0, m(5), -1, 2) is None
    assert remaining(stale, -1, m(4), -1, 2) is None
    assert remaining(stale, 0, m(4), 0, 2) is None


def test_new_opposite_or_gap():
    assert remaining([(m(4), -1), (m(3), 1), (m(2), 1)], 0, m(3), -1, 2) is None
    assert remaining([(m(4), -1), (m(2), -1)], 0, m(3), 1, 2) is None
    assert remaining([(m(4), -1)], 0, m(3), 1, 1) == ["2024-04", 1, -1]


def test_local_source_is_not_the_previous_action():
    assert alarms({"A": -1, "J": 1, "L": 0, "N": -1}, True) == {
        "P": -1,
        "B": 0,
        "C": 0,
        "D": 1,
    }
    assert alarms({"A": 0, "J": 1, "L": 1, "N": -1}, False) == dict.fromkeys("PBCD", 0)
