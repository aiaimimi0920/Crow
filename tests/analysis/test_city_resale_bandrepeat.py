import pytest

from scripts.analysis.city_resale_bandrepeat import adjacent, fresh_month, predict
from scripts.analysis.run_city_resale_bandrepeat import runs


def test_repetition_is_not_just_delaying():
    f, n = predict(2, 0, True, True, False)
    assert n == 1 and f["O"] == -1 and f["P"] == 2
    f, n = predict(2, n, True, True, False)
    assert n == 2 and f["S"] == f["P"] == -1 and f["F"] == 2
    f, n = predict(2, n, True, True, True)
    assert n == 3 and f["T"] == f["F"] == -1 and f["S"] == 2
    f, n = predict(2, n, False, True, False)
    assert n == 0 and f["D"] == -1 and f["P"] == 2
    assert predict(2, 2, False, False, False)[0]["D"] == 2
    with pytest.raises(ValueError):
        predict(-1, 1, True, True, False)


def test_adjacent_origin_and_distinct_price_reports():
    a = {
        "issued_on": "2025-12-12",
        "origin": "2025-12-12",
        "reference_month": "2025-10",
    }
    b = {
        "issued_on": "2026-01-12",
        "origin": "2026-01-12",
        "reference_month": "2025-11",
    }
    assert adjacent(a, b)
    for k, value in a.items():
        assert not adjacent(a, {**b, k: value})


def test_last_episode_not_lost():
    rows = [
        {"cities": {"甲": {"streak": s, "observed_sign": v}}}
        for s, v in [(1, 1), (0, -1), (1, -1), (2, -1), (3, 1)]
    ]
    z = runs(rows)
    assert z["1"]["first_loss"] == z["3"]["second_gain"] == z["3"]["later_loss"] == 1


def test_fresh_comparison_excludes_touching_intervals():
    row = {
        "public_by_day": "2025-12-15",
        "ticks": {
            "resale": {"甲": [[998, 1000]] * 3},
            "new": {"甲": [[999, 1000]] * 3},
        },
    }
    assert not fresh_month(row, "甲", "2025-12-15")
    with pytest.raises(ValueError):
        fresh_month(row, "甲", "2025-12-14")
