import numpy as np
import pytest

from scripts.analysis.city_resale_bandduel import Fit, decide, design, settle
from scripts.analysis.city_resale_callpair import Call


def test_peers_exclude_target_and_count_flat_votes():
    a = Call(2, None, {"G": True})
    b = Call(-1, None, {"G": False})
    zero = Call(0, None, None)
    x = design({"a": (a, b), "b": (a, a), "c": (zero, zero)})
    assert x == {"a": [1, 1, 1 / 3, 0.5, -0.5, 1, 0]}
    assert design({"a": (a, Call(-1, None, None)), "b": (b, b)}) == {}
    with pytest.raises(ValueError):
        design({"a": (a, b)})


def test_month_weight_and_mae_veto():
    f = Fit()
    x = [1, 1, 0, 1, 1, 1, 0]
    for _ in range(35):
        f.add([(x, [1, -1])])
    f.add([])
    assert not f.models()
    f.add([(x, [-1, 1])] * 50)
    a = Call(1, None, {"G": True})
    b = Call(-1, None, {"G": False})
    out, gains = decide(a, b, x, f.models())
    assert np.allclose(gains["P"], [34 / 36, -34 / 36])
    assert out["S"] == out["T"] == 1 and out["P"] == out["G"] == -1


def test_settle_excludes_own_and_protected_labels():
    h = {g: Fit() for g in ("primary", "fresh", "wide")}
    c = {"observed_pct": -2, "early": Call(-1, None, None), "call": Call(2, None, None)}
    settle(
        {"cities": {"a": c}},
        {"a": [1] * 7, "b": [1] * 7},
        {"a": "fresh", "b": "primary"},
        {"fresh", "wide"},
        h,
    )
    assert h["fresh"].n == 0 and h["primary"].n == h["wide"].n == 1
    assert list(h["wide"].xy[0]) == [1, 3]
