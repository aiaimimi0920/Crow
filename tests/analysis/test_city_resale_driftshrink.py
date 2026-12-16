"""Regression boundaries for raw and sign-preserving shrinkage."""

from scripts.analysis.city_resale_driftshrink import gates, predict


def test_controls_keep_original_sign_even_on_crossing():
    assert predict(-1, -6, 9) == {"A": -1, "P": 2, "C": -2, "D": 4, "B": -4}
    assert predict(1, 6, -9) == {"A": 1, "P": -2, "C": 2, "D": -4, "B": 4}


def test_crossing_zero_cannot_create_or_remove_coverage():
    for value, offset, m in [(0, 2, 2), (1, 2, -1), (-1, None, None)]:
        assert set(predict(value, offset, m).values()) == {value}


def test_diagnostics_cannot_replace_primary():
    stress = {a: {"adverse": 1, "spaced": 1} for a in "PD"}
    scores = {a: {"hits": 10, "mae_pp": 1} for a in "APBCD"}
    q = {"scores": scores, "wrong_delta": dict.fromkeys("PBCD", 0)}
    pairs = {
        a: {"ci": [[1, 1]], "drop_year": 1}
        for a in ("PA", "PD", "DA", "CA", "CB", "BA")
    }
    assert all(gates({"all": q}, pairs, stress).values())
    pairs["CB"]["ci"][0][1] = 0
    q["wrong_delta"]["P"] = 1
    assert gates({"all": q}, pairs, stress) == {
        "P": False,
        "B": True,
        "D": True,
        "C": False,
    }
