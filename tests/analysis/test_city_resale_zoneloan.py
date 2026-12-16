from scripts.analysis.city_resale_zoneloan import decide


def test_preserve_existing_withdrawals_and_separate_standalone_arm():
    f, tag = decide(-1, 2, -0.4, (2, 4, 5), None)
    assert tag == "covered" and f["O"] == -1 and f["S"] == f["B"] == -0.4
    f, tag = decide(-1, 2, 2, (2, 4, 5), None)
    assert tag == "missing" and f["B"] == -1 and f["C"] == f["S"] == 2


def test_double_lead_protects_and_exact_tenth_is_not_a_lag():
    s = {"S": 1, "U1": 0, "V": -1}
    f, tag = decide(-3, 2, 2, (2, 4, 5), s)
    assert tag == "protected" and f["B"] == f["R"] == -2 and f["S"] == 2
    s["S"] = 0
    f, tag = decide(-1, 2, 2, (2, 3, 5), s)
    assert tag == "not_late" and f["S"] == 2 and f["Q"] == -1
    f, tag = decide(-1, 2, 2, (2, 4, 5), s)
    assert tag == "changed" and f["S"] == -1 and f["D"] == 2


def test_same_sign_flat_or_incomplete_preserves_X():
    for first, a, x, rates in [
        (1, 2, -1, (2, 4, 5)),
        (0, 1, 1, (2, 4, 5)),
        (-1, 2, 2, None),
    ]:
        f, tag = decide(first, a, x, rates, None)
        assert f["S"] == x and f["O"] == a and tag is None
