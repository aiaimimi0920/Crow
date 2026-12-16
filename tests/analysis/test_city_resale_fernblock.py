from datetime import date

import pytest

from scripts.analysis.city_resale_fernblock import (
    block,
    fit,
    moments,
    observed,
    predict,
    split,
)


def test_unique_city_and_common_turn_direction():
    assert split([(1, 0.5)]) == [[0.5, 0.0, 0.0, 0.5]]
    assert split([(1, 0.5), (1, 0.0), (-1, -0.5)]) == [
        [0.0, 0.25, 0.25, 0.5],
        [0.0, 0.25, -0.25, 0.0],
        [0.0, -0.5, 0.0, -0.5],
    ]
    assert block("2020-06-12") == "2020-01"
    assert block("2020-07-12") == "2020-07"


def test_equal_month_penalty_and_opposing_slopes():
    a = moments([(1, 0.5), (1, -0.5)], [(1.0, -1.0), (-1.0, 1.0)])
    assert a == moments([(1, 0.5), (1, -0.5)] * 5, [(1.0, -1.0), (-1.0, 1.0)] * 5)
    assert fit([a] * 11) is None
    weights = fit([a] * 12)
    assert weights[:2] == [[0.0, 0.0], [0.0, 0.0]]
    assert weights[2] == weights[3] == pytest.approx([6 / 3.25, -6 / 3.25])
    base = [[0.5] * 3, [0.5] * 3]
    assert predict(base, [0.0, 0.0, 0.0, 0.0], weights)[2] == ""
    assert predict(base, [0.0, 0.0, 0.5, 0.5], weights)[2] == "PBC"
    assert predict(base, [0.0, 0.0, -0.5, -0.5], weights)[2] == "D"


def test_same_day_calendar_release_excluded_even_if_issued_later_in_block():
    cal = {date(2020, m, 1): (date(2021, 1, 12), {}) for m in range(2, 8)}
    with pytest.raises(ValueError, match="block opening"):
        observed("2020-01-12", [], {}, "2021-01-12", cal)
