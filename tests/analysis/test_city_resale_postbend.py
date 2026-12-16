from fractions import Fraction

from scripts.analysis.city_resale_postbend import ceiling, endpoint, flags


def test_endpoint_is_pessimistic():
    assert endpoint([3, 5, 7, 9], 1) == Fraction(1, 3)
    assert endpoint([3, 5, 7, 9], -1) == Fraction(-5, 7)


def test_laggard_needs_recovery():
    pool = {k: [[10, 11, 10, 10], [9, 10, 10, 10]] for k in "abc"}
    pool["d"] = [[7, 8, 10, 10], [11, 12, 10, 10]]
    assert flags("d", pool, -1) == "PBCD"
    pool["a"][1] = [12, 13, 10, 10]
    assert flags("d", pool, -1) == "PBC"
    pool["b"][1] = [12, 13, 10, 10]
    assert flags("d", pool, -1) == "B"
    pool.pop("b")
    assert not flags("d", pool, -1)


def test_upper_bound_cannot_break_identical_pairs():
    inputs = {
        t: {"k": {"ratios": [[3, 4, 5, 6], [1, 2, 3, 4]], "magnitude": 1}} for t in "ab"
    }
    ledger = [
        {"origin": t, "city": "k", "net": n, "h": -1}
        for t, n in zip("ab", (-1, 1), strict=True)
    ]
    q = ceiling(ledger, inputs)["proofs"]
    assert q["RFW"]["max_net"] == 0 and q["monthly"]["max_net"] == 1
