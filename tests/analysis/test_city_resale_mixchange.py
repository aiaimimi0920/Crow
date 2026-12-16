from datetime import date, timedelta
from fractions import Fraction

import pytest

from scripts.analysis import city_resale_mixchange as model


def test_neither_late_anchor_nor_stale_prior_can_replace_missing_month():
    now = {"end": date(2024, 3, 3), "vendor": "wind"}
    assert model.reason(now, None) == "missing"
    assert model.reason(now, {**now, "vendor": "other"}) == "vendor"
    for delta in (21, 27, 28, 35):
        assert model.reason(
            now, {**now, "end": now["end"] - timedelta(days=delta)}
        ) == ("overlap" if delta < 28 else "paired")
    with pytest.raises(ValueError, match="unavailable"):
        model.prepare(
            {"x": {"code": "x", "ready": date(2024, 3, 12)}},
            {"2024-03": {"code": "x", "public": "2024-03-12"}},
            {},
        )


def test_growth_with_and_without_actual_volume_increase():
    def group(a, r, n, count):
        return model.levels({j: ([a, r], [25, n]) for j in range(count)})

    old = group(20, 5, 10, 3)
    assert old["area"] == (Fraction(39, 2), Fraction(41, 2))

    def flags(area, r=20, n=-10):
        return model.changes(group(area, r, n, 4), old, "wind")["rules"]

    assert flags(21) == {
        "B": True,
        "C": True,
        "Y": True,
        "P": False,
        "H": False,
        "R": True,
    }
    assert flags(22)["P"]
    assert flags(22, 20, 12)["H"]
    assert flags(22, 6)["Y"] and not flags(22, 6)["B"]


def test_city_weighted_and_missing_drop():
    assert model.timing([])["mean"] is None
    a = ("x", "2022", "2023", 1)
    b = ("b", "2023", "2024", 0)
    v = model.timing([a, a, b])
    assert v["mean"] == 0.5 and v["omit_city"] == 0 and v["omit_year"] is None


def test_no_cross_supplier_pair_or_overlapping_targets():
    def obs(i, v, s):
        return (
            i,
            str(2020 + i // 12),
            {
                "volume": {"vendor": v, "delta": {k: (i, i) for k in model.FIELDS}},
                "forecast_sign": {"A": -1},
                "observed_sign": s,
            },
        )

    series = {"x": [obs(0, "a", -1), obs(5, "a", 1), obs(6, "b", 1), obs(12, "a", 1)]}
    v = model.rank(series)["down_mix"]
    assert v["mean"] == 1 and v["pairs"] == 1 and v["omit_city"] is None
