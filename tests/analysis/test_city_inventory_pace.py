import pytest

from scripts.analysis.run_city_inventory_pace import decide, fading


def test_pace_strictly_beyond_rounding():
    assert not fading([1002] * 3 + [1001])
    assert fading([1003] * 3 + [1001])
    assert not fading([1001, 1002, 1003, 1001])
    with pytest.raises(ValueError):
        fading([1003] * 3)


def test_pace_only_when_confirming_an_existing_warning_route():
    f = dict.fromkeys("UQTDZB", 2)
    slow = [1005] * 3 + [1001]

    def call(resale=slow, new=slow, broad=False, gap=2, falling=True, loan=1, prior=2):
        result = decide(
            f, {**f, "X": 2, "B": prior}, resale, new, broad, gap, falling, loan
        )
        return [result["forecast_pct"][j] for j in "BMN"], result["branch"]

    assert call() == ([-1, -1, 2], "funds")
    assert call(broad=True) == ([-1, -1, 2], "both")
    assert call(broad=True, falling=False) == ([-1, -1, 2], "brake")
    assert call(new=[1001] * 4) == ([2, -1, 2], "funds")
    assert call(gap=-2) == ([2] * 3, None)
    assert call(gap=-2, loan=-1) == ([-1, -1, 2], "funds")
    assert call(resale=slow[:3] + [1000]) == ([2] * 3, None)
    assert call(prior=-1) == ([-1] * 3, None)
    assert call(resale=[], new=[]) == ([2] * 3, None)
    with pytest.raises(ValueError):
        call(prior=-2)
