from scripts.analysis.city_resale_dipfactor import choose, turn


def test_turn_requires_two_prior_directions():
    assert turn(1, 1, -1) == -1 and turn(-1, -1, 1) == 1
    assert turn(0, 0, -1) == turn(1, 0, -1) == turn(1, -1, -1) == 0


def test_self_excluded_even_if_voter_and_selector_differ():
    pools = [{"x", "y"}, {"z"}]
    old = {"x": {"A": 1, "R": -1}, "y": {"A": -1, "R": -1}, "z": {"A": -1, "R": -1}}
    now = {"x": {"A": -1, "R": 1}, "y": {"A": -1, "R": -1}, "z": {"A": 1, "R": -1}}
    ticks = {"x": 998, "y": 1000, "z": 1000}
    assert choose([old, old, now], pools, ticks, "AR") == {
        "x": {"local": ["A"], "ballots": {"A": [0, 1, 1]}}
    }
    assert not choose([{}, old, now], pools, ticks, "AR")
    assert not choose([old, old, now], pools, {**ticks, "x": 999}, "AR")
