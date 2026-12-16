from fractions import Fraction

from scripts.analysis.city_resale_rollprior import adjusted, split


def test_prevent_single_vote_from_becoming_six_more():
    mass = [Fraction(3, 4), 0, 0, Fraction(1, 4)]
    assert adjusted(mass, [1, 1, 0, 0]) == ("B", [0.25, 1, 2.5 / 7, 0.25])
    assert adjusted(mass, [0, 0, 0, 0]) == ("", [0.25] * 4)
    assert adjusted(mass, [3, 3, 3, 3])[0] == "BC"
    assert adjusted(mass, [4, 4, 4, 4])[0] == "PBC"


def test_count_removed_wins_separately_from_new_errors():
    q = split(
        [
            {"actions": "B", "net": 1},
            {"actions": "P", "net": -1},
            {"actions": "PB", "net": 0},
        ]
    )
    assert (
        q["removed"] == [1, 0, 0] and q["added"] == [0, 1, 0] and q["both"] == [0, 0, 1]
    )
