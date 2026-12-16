from collections import defaultdict

import pytest

from scripts.analysis.city_fold_range import calls, learn, limits, tags


def test_exclude_full_cohort_and_keep_integer_boundary():
    ids = {"a": 1, "b": 1, "c": 2, "d": 3}
    assert limits({"a": 999, "b": 999, "c": -5, "d": 4}, ids, 1) == (-1, 9)
    with pytest.raises(ValueError, match="no other"):
        limits({"a": 1, "b": 2}, ids, 1)
    f = {"layer": 2, "band": 0}
    assert tags(0.01, f, 400000, -100000) == {
        "T": ("T", 0),
        "B": ("B", 0),
        "L": ("L", None),
    }
    assert tags(0.01, f, 400000, -99999) == {"T": ("T", 0)}
    assert tags(0.01, f, 400000, 100000) == {}
    assert not tags(0, None, 0, 10)


@pytest.mark.parametrize(
    "n,h,q,a",
    [(1, 3, 2, 2), (1, 3, -2, 1), (-3, -1, 2, -1), (-3, -1, -4, -3), (0, 0, 2, 0)],
)
def test_ranges_do_not_flip(n, h, q, a):
    p = calls(n, h, (q * 10**7, 2 * 10**7), {}, {})
    assert p["A"] == a and p["B"] == n and p["V"] == (-2 if n < 0 else 2 if n else 0)


def test_no_fallback_and_no_borrowing_target_labels():
    keys = {"B": ("B", 0), "L": ("L", None)}
    p = calls(1, 2, (-(10**7), 10**7), keys, {keys["L"]: (0.25, -2, 36)})
    assert p["B"] == 1 and p["L"] == p["D"] == -0.5
    histories = {g: defaultdict(list) for g in ("x", "y")}
    batch = {
        k: {
            "forecast_sign": {"N": 1},
            "observed_pct": y,
            "observed_sign": 1 if y > 0 else -1,
            "keys": keys,
        }
        for k, y in zip("abcd", (9, -4, 1, 7))
    }
    learn(histories, batch, {"a": "x", "b": "y", "c": "y", "d": "z"}, {"x", "y"})
    assert histories["x"]["B", 0] == [(0.5, -1.5)]
    assert histories["y"]["L", None] == [(1, 9)]
