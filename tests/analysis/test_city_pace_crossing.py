import pytest

from scripts.analysis.run_city_pace_crossing import crossing, decide, fading


def test_both_sides_need_old_sign_and_clear_loss_of_speed():
    for s in (-1, 1):
        assert fading([1000 + s * 3] * 3 + [1000 + s], s)
        assert not fading([1000 + s * 2] * 3 + [1000 + s], s)
        assert not fading([1000 + s * 3] * 3 + [1000], s)
    with pytest.raises(ValueError):
        fading([999] * 4, 0)
    assert crossing([8, 8, 7, 9], 16)
    assert not crossing([8, 9, 7, 9], 16)
    assert not crossing([8, 8, 7, 8], 16)


@pytest.mark.parametrize("s", [-1, 1])
def test_exclude_local_and_require_both_cohorts(s):
    f = dict.fromkeys("UQTDZB", s * 2)
    old = {**f, "X": s * 2}

    def group(n, count):
        return {str(j): 1000 if j < count else 1000 + s for j in range(n)}

    rows = [
        ({**group(51, 25 + int(i == 3)), "city": v}, group(16, 8 + int(i == 3)))
        for i, v in enumerate([1000 + s * 4] * 3 + [1000 + s])
    ]
    out = decide(f, old, "city", rows)
    assert out["counts"] == [[25, 25, 25, 26], [8, 8, 8, 9]]
    assert out["forecast_pct"]["B"] == -s
    rows[0][1]["8"] = 1000
    out = decide(f, old, "city", rows)
    assert [out["forecast_pct"][k] for k in "BMN"] == [2 * s, -s, 2 * s]
    assert decide(f, old, "city", [])["forecast_pct"]["M"] == 2 * s
