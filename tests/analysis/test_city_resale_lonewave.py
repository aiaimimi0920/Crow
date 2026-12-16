from itertools import combinations_with_replacement, product

from scripts.analysis.city_resale_lonewave import actions, ceilings, monotone


def test_isolated_move_must_have_at_least_one_peer_exit():
    assert actions(0, 0, True, False) == "B"
    assert actions(0, 1, True, False) == "PABC"
    assert actions(0, 3, False, False) == "C"
    assert actions(1, 2, True, False) == "A"
    assert actions(5, 0, True, True) == "D"


def test_all_two_by_three_grids_against_brute_force():
    for weights in product((-1, 0, 1), repeat=6):
        points = dict(zip(product((1, 4), (0, 3, 5)), weights, strict=True))
        optimum = max(
            sum(weights[:a]) + sum(weights[3 : 3 + b])
            for a, b in combinations_with_replacement(range(4), 2)
        )
        assert monotone(points) == optimum
    assert monotone({}) == 0


def test_tied_actions_not_separable_but_signs_are():
    rows = [
        {"counts": [[0, 2]], "forecast_sign": {"J": h}, "observed_sign": y, "record": r}
        for h, y, r in ((1, 1, False), (1, -1, True), (-1, 1, True))
    ]
    assert ceilings(rows, 0, False)["both"] == [1, 1, 1]
    assert ceilings(rows, 0, True)["both"] == [2, 2, 2]
