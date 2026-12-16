import pytest

from scripts.analysis import city_resale_termlift as model


def test_joint_bounds_tighten_in_both_directions():
    assert model.restrict((10, 12), (0, 20), (4, 5)) == (5, 8)
    assert model.restrict((-2, 0), (-6, -1), (2, 4)) == (-6, -2)
    with pytest.raises(ValueError, match="infeasible"):
        model.restrict((10, 11), (0, 4), (0, 5))


def test_aggregate_reverses_negative_endpoints_and_rejects_late_reports():
    terms = {
        "state": "paired",
        "month": "2018-03",
        "coefficients": {"2018-03": 1, "2017-03": -1},
        "short": (1, 10),
        "long": (-2, 4),
    }
    index = {
        "2017-03": {"day": "2017-04-10", "short": (-1, 1), "long": (4, 5)},
        "2018-03": {"day": "2018-04-10", "short": (2, 5), "long": (1, 3)},
    }
    assert model.aggregate(terms, index, "2018-04-11") == {
        "short": (1, 6),
        "long": (-4, -1),
    }
    with pytest.raises(ValueError, match="late"):
        model.aggregate(terms, index, "2018-04-10")
    with pytest.raises(ValueError, match="widened"):
        model.aggregate(dict(terms, short=(1, 1)), index, "2018-04-11")


def test_restore_only_persistently_negative_calls_with_local_confirmation():
    f = {"N": -1, "D": -1, "A": -1, "U": 0.1}
    ev = {"long": (-1, 1), "short": (2, 2)}
    bounds = {"long": (-2, -0.5), "short": (1, 4)}
    p = model.decide(f, -1, ev, bounds, 1000)
    assert p["B"] == 0.1 and p["C"] == p["T"] == -1
    assert model.decide(f, 1, ev, bounds, 1001)["B"] == -1
    assert model.decide(f, -1, ev, None, 1001)["B"] == -1
    assert model.decide(dict(f, U=0), -1, ev, bounds, 1001)["B"] == -1
    assert model.decide(f, -1, ev, dict(bounds, short=(0, 4)), 1001)["B"] == -1
