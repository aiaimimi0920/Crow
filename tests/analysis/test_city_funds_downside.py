import pytest

from scripts.analysis.run_city_funds_downside import decide, first


def test_only_downside_and_no_double_flip():
    for x, n, b, expected in [
        (2, -1, -1, [-1, 2, -1]),
        (2, 2, -1, [-1, -1, 2]),
        (-2, -2, 1, [-2] * 3),
    ]:
        f = dict.fromkeys("UQTDZB", x)
        p = decide(f, {**f, "X": x, "N": n, "B": b})["forecast_pct"]
        assert [p[k] for k in "BMN"] == expected
    with pytest.raises(ValueError):
        decide(f, {**f, "X": x, "N": 1, "B": 2})


def test_first_per_city_reset_after_gap():
    def row(flag):
        f = dict.fromkeys("UQTDZB", 2)
        return {
            **decide(f, {**f, "X": 2, "N": 2, "B": -1 if flag else 2}),
            "observed_pct": -2,
            "observed_sign": -1,
        }

    ws = [{"cities": {"a": row(i != 2), "b": row(i > 0)}} for i in range(5)]
    result = first(ws)
    assert result["n"] == result["net"] == 3
