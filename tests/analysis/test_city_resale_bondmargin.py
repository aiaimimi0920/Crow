"""Exact ties and blocked gain directions cannot be split retrospectively."""

from scripts.analysis.city_resale_bondmargin import candidate, certificate


def test_strict_decimal_margin():
    z = candidate(0.4, {"local": -0.1, "overall": -0.2, "n": 3})
    assert z["R"] == "1/4" and z["actions"] == "CD"
    assert candidate(-1, {"local": 0, "overall": -1, "n": 12}) is None


def test_cannot_select_ties_separately():
    rows = [{"R": "1/2", "Y": "0", "net": 1}, {"R": "0.5", "Y": "1", "net": -1}]
    assert certificate(rows, "RY", ())["max_net"] == 0
    assert certificate(rows, "Y", ())["n"] == 1


def test_incomparable_rows_can_be_separated():
    rows = [{"R": "1", "Y": "2", "net": 1}, {"R": "2", "Y": "1", "net": -1}]
    assert certificate(rows, "R", ())["max_net"] == 0
    assert certificate(rows, "RY", ())["selected"] == [0]
