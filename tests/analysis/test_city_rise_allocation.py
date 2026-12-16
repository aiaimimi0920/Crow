from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_rise_allocation import quota, relative, roll, trailing
from scripts.analysis.city_rise_diagnostics import attribution
from src.analysis.six_month.contracts import add_months


def test_quota_preserves_zero_and_does_not_resolve_ties_by_city_name():
    signs = {"a": 1, "b": 1, "c": -1, "d": -1, "e": 0}
    assert quota(signs, {"a": 0, "b": 1, "c": 2, "d": 1, "e": 3}) == {
        "a": -1,
        "b": 1,
        "c": 1,
        "d": -1,
        "e": 0,
    }
    assert quota(signs, {"a": 0, "b": 0, "c": 2, "d": -1, "e": 3}) == signs
    assert relative((5,), [(1,), (5,), (7,), (2,)]) == [0.25]


@pytest.mark.parametrize("stage", ["initial", "revision"])
def test_reference_fit_excludes_latest_price_and_all_future_changes(stage):
    first = date(2013, 1, 1)
    ref = {
        add_months(first, i): (
            add_months(first, i + 1).replace(day=16),
            {k: 99.9 if j < 8 else 100.1 for j, k in enumerate(BASKET)},
        )
        for i in range(72)
    }
    fits = roll(ref, stage)
    m = min(fits)
    assert fits[m].n == 36 and fits[m].train_end == add_months(m, -1)
    for i, (_, values) in ref.items():
        if i >= m:
            values.update(dict.fromkeys(BASKET, 101.2))
    assert roll(ref, stage)[m] == fits[m]
    with pytest.raises(ValueError, match="unpublished"):
        trailing(ref, m, add_months(m, 1).replace(day=12), BASKET[0])


def test_month_bound_excludes_abstentions_and_does_not_swap_across_dates():
    def cell(y, z):
        return {"observed_sign": y, "forecast_sign": {"U": 1, "Q": -1, "D": z, "Z": z}}

    first = {"origin": "2022-01-12", "cities": {"a": cell(1, -1), "b": cell(1, 0)}}
    second = {"origin": "2022-02-12", "cities": {"a": cell(-1, 1), "b": cell(-1, -1)}}
    g = attribution([first, second])
    assert g["swap_pairs"] == 0 and g["missed_up"] == 1
    assert g["restore_u"] == {"gain": 1, "loss": 1}
