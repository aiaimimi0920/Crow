import numpy as np

from scripts.analysis.city_resale_duel import contrasts, estimate, match


def test_only_mixed_months_and_eligible_donors_form_pairs():
    x = {k: np.full(8, i) for i, k in enumerate("abcd")}
    x["e"] = None
    labels = {
        k: {"observed_sign": s} for k, s in zip("abcde", [1, -1, 0, 1, -1], strict=True)
    }
    assert contrasts(x, labels, "acde") is None
    assert np.array_equal(contrasts(x, labels, "abc"), np.full((1, 8), -1))


def test_equal_month_weight_and_opposite_signal_can_overcome_prior():
    row = np.array([[-2, 0, 0, 0, 0, 0, 0, 0]], dtype=float)
    a = [(t, row) for t in range(24)]
    assert estimate(a[:-1], "B") is None
    first = estimate(a, "B")
    assert first[0] < 0
    a[0] = (0, np.repeat(row, 50, axis=0))
    assert np.allclose(first, estimate(a, "B"))
    assert not np.any(estimate(a, "C"))


def test_no_exchanges_without_clear_inversion_and_missing_features_not_used():
    x = {
        k: np.array(v)
        for k, v in {"a": [-1, 2], "b": [1, 1], "c": [1, 1], "d": [-1, 1]}.items()
    }
    x["e"] = None
    assert match(x, x, None) == {}
    assert not match(x, x, np.array([1, 0]))
    assert match(x, x, np.array([0, 1])) == {"a": "b", "b": "a"}
    assert not match(x, x, np.array([0, 1e-9]))
