"""Only opposite rates qualify; batch ties cannot be counted as net gains."""

from scripts.analysis.city_resale_shiearly import diagnose, flags


def test_sign_and_grid():
    assert flags([3, 5, -201, -201, 203, 300], 1) == "PBCD"
    assert flags([-3, -5, 201, 201, -203, -300], -1) == "PBCD"
    assert flags([3, 5, -201, -200, 203, 300], 1) == "BC"
    assert flags([2, 5, -201, -201, 203, 300], 1) == "D"


def test_binding_and_overlap():
    events = [
        ("2023-01-12", "a", 1, 1),
        ("2023-01-12", "b", 1, -1),
        ("2023-01-12", "c", -1, 1),
        ("2023-06-12", "a", 1, 1),
        ("2023-07-12", "a", 1, 1),
    ]
    assert diagnose(reversed(events)) == {
        "n": 5,
        "rescues": 4,
        "harm": 1,
        "spaced_rescues": 3,
        "by_batch": [3, 1, 0],
        "hindsight_only": 3,
    }
