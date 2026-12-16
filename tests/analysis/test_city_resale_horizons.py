from datetime import date

import numpy as np
import pytest

from scripts.analysis import city_resale_horizons as h
from src.analysis.six_month.contracts import add_months


def test_all_six_tasks_separate_release_days():
    months = [add_months(date(2019, 1, 1), i) for i in range(13)]
    cal = {
        m: {
            "public_by_day": str(add_months(m, 1).replace(day=16)),
            "ticks": {"a": [1000]},
        }
        for m in months
    }
    schedule = [{"origin": str(m.replace(day=12))} for m in months]
    schedule[-1].update(reference_month="2019-12", issued_on="2020-01-16")
    history = [[] for _ in range(6)]
    h.extend(history, cal, ["a"], schedule, 12)
    assert list(map(len, history)) == [10, 9, 8, 7, 6, 5]
    cal[months[10]]["public_by_day"] = "2020-01-16"
    with pytest.raises(ValueError, match="unpublished"):
        h.extend([[] for _ in range(6)], cal, ["a"], schedule, 12)


def test_published_prefix_and_direct_equivalence():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(2, 45, 7))
    series = [rng.normal(size=(41 - i, 2)) for i in range(6)]
    y = rng.choice([-1, 1], (36, 2))
    b, c, t, d = h.predict(x, series, y)
    np.testing.assert_allclose(t, c.sum(axis=1))
    np.testing.assert_allclose(b[:, -1], c[:, -1])
    series[0][-1] += 10
    x[:, 41:44] += 1000
    z = h.predict(x, series, y)
    assert not np.allclose(b[:, 0], z[0][:, 0])
    np.testing.assert_allclose(b[:, 1:], z[0][:, 1:])
    for old, current in zip((c, t, d), z[1:], strict=True):
        np.testing.assert_allclose(old, current)


@pytest.mark.parametrize("s", [-1, 1])
def test_require_both_halves_not_a_single_outlier(s):
    v = np.array([-5, 0, 0, 1, 1, 1]) * s
    z = np.full(6, -s)
    p = h.decide(s, v, z, z, 0, 0)
    assert p["L"] == p["S"] == -s / 2
    assert p["B"] == p["Q"] == s
    assert p["F"] == p["C"] == -s / 2
    assert set(h.decide(0, v, z, z, -1, 1).values()) == {0}
