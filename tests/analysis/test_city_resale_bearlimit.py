"""Exercises for score ties and the difference between group and city thresholds."""

from scripts.analysis.city_resale_bearlimit import rank, study


def test_equal_ranks_and_separate_city_gates():
    ranks = rank({"x": 0.2, "y": 0.2, "z": 0.7})
    assert ranks == {"x": 1 / 3, "y": 1 / 3, "z": 5 / 6}
    rows = [
        {"city": k, "S": 0.2, "R": ranks[k], "F": -1, "net": y}
        for k, y in zip("xyz", [1, -1, 0], strict=True)
    ]
    q = study(rows)["proofs"]
    assert q["SRF"]["max_net"] == 0 and q["city_S"]["max_net"] == 1


def test_non_dominated_exception_only_exists_in_two_dimensions():
    rows = [
        {"city": "x", "S": s, "R": r, "F": -1, "net": y}
        for s, r, y in ((0.5, 0.5, 1), (0.2, 0.8, -1), (0.9, 0.2, -1))
    ]
    q = study(rows)["proofs"]
    assert q["S"]["max_net"] == q["R"]["max_net"] == 0
    assert q["SR"]["max_net"] == 1 and q["SR"]["selected"] == [0]
