from scripts.analysis import city_resale_monthpair as model


def test_touching_bounds_are_not_growth_leads():
    flags, tag = model.classify([3, 5], [2, 1], 1003, 1002)
    assert tag == "unclear" and flags["R"] and not flags["C"] and not flags["B"]
    assert model.classify([0, 5], [-5, 1], 1003, 1001)[0] == dict.fromkeys(
        "BCYPHR", False
    )


def test_relative_strength_does_not_require_absolute_gain():
    flags, tag = model.classify([5, 12], [3, 10], 997, 995)
    assert tag == "support" and flags["B"] and not flags["P"]
    flags, tag = model.classify([5, 12], [3, 10], 997, 999)
    assert tag == "cut" and flags["Y"] and not flags["B"]


def test_blind_does_not_move_allocations_across_months():
    out = model.contrast(
        {
            "a": [(True, 1), (False, -1), (False, -1)],
            "b": [(True, -1)],
            "c": [(False, 1)],
        }
    )
    assert out["excess"] == "4/3" and out["without_best"] == "0"
    assert out["months"] == [["a", 3, 1, 1, "-1/3"], ["b", 1, 1, -1, "-1"]]
