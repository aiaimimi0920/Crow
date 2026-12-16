import pytest

from scripts.analysis.city_resale_synthgap import (
    SCALE,
    ballot,
    compare,
    features,
    outside,
    seats,
)


def test_split_last_seat_and_all_ties():
    cut, w = seats({i: min(i, 5) for i in range(16)})
    assert cut == 5 and sum(w.values()) == 66 and w[0] == 11 and w[15] == 1
    _, w = seats(dict.fromkeys(range(16), 12))
    assert len(w) == 16 and set(w.values()) == {6}
    with pytest.raises(ValueError, match="complete"):
        seats({1: 1})


def test_three_month_product_signed_stress_and_rounding():
    prices = {0: features([998, 1000, 1001], 1), 1: features([1000] * 3, -0.2)}
    a = compare(0, 1, {1: 1}, prices)
    b = compare(0, -1, {1: 1}, prices)
    assert a[:3] == b[:3] == pytest.approx([-0.2, -0.1002, -0.3002])
    assert b[3] < a[2] < a[3]
    assert features([1000] * 3, 1.0000000000005)[0] == SCALE


def test_disjoint_folds_and_missing_history():
    pools = {str(i): list(range(i * 16, i * 16 + 16)) for i in range(3)}
    ticks = dict.fromkeys(range(48), [1000] * 39)
    values = {k: features(v, -1) for k, v in ticks.items()}
    groups, flags = ballot(0, 1, pools, ticks, values)
    assert flags == "PBCD" and set(groups) == {"1", "2"}
    values.pop(47)
    assert ballot(0, 1, pools, ticks, values) is None


def test_remove_overlapping_not_adjacent_windows():
    assert not outside("2022-01-12")
    assert outside("2021-12-12")
    assert not outside("2025-11-12")
    assert outside("2025-10-12")
