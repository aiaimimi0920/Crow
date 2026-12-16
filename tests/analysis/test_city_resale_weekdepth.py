from datetime import date, timedelta

import pytest

from scripts.analysis import city_resale_weekdepth as model


def test_last_pair_and_printed_precision():
    pairs = [[(2, True)], [(1, True)], [(1, True)]]
    assert not model.sustained(pairs)
    assert model.sustained(pairs, center=True)
    pairs[-1] = [(2, False)]
    assert model.sustained(pairs)
    assert model.sustained(pairs, interior=True) is None
    pairs[1] = [(-1, True)] * 3
    pairs[0] = [(4, True)]
    assert model.sustained(pairs)
    assert not model.sustained(pairs, weighted=True)
    assert not model.sustained([pairs[0], pairs[2], pairs[1]])


def test_no_mixing_vendors_or_late_weeks():
    day = date(2024, 7, 12)
    rows = []
    for month, d in enumerate([26, 23, 29, 26, 31, 28], 1):
        end = date(2024, month, d)
        rows.append((end, end + timedelta(days=2), "wind", {"北京": [month]}))
    assert model.cohorts(rows, day)["北京"][1] == [[(3, True)]] * 3
    end, ready, v, cities = rows[-1]
    for other in [
        (end, day, v, cities),
        (end, ready, "ifind", cities),
        (end - timedelta(days=7), ready, v, cities),
    ]:
        assert not model.cohorts(rows[:-1] + [other], day)
    with pytest.raises(ValueError, match="duplicate"):
        model.cohorts(rows + rows[-1:], day)


def test_nonmatching_weeks_do_not_enter_average():
    day = date(2024, 7, 12)
    rows = [
        (date(2024, m, d), date(2024, 7, 1), "wind", {"北京": [10]})
        for m, d in enumerate([26, 23, 29, 26, 31, 28], 1)
    ]
    rows.append((date(2024, 4, 19), date(2024, 4, 30), "wind", {"北京": [999]}))
    assert model.cohorts(rows, day)["北京"][1][0] == [(0, True)]
