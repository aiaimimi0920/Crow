import pytest

from scripts.analysis.run_city_cycle_stress import join, worst


def test_nonoverlap_gap_and_earliest_tie():
    net = [0] * 48
    net[0], net[17], net[18] = 10, 8, 7
    assert worst(net, 12, False) == (7,)
    assert worst(net, 12, True) == (0, 18)
    assert worst([0] * 48, 12, True) == (0, 18)
    assert worst([0] * 30, 12, True) == (0, 18)
    assert worst([-2] * 20 + [-1] * 12, 12, False) == (20,)
    with pytest.raises(ValueError, match="insufficient"):
        worst([1] * 24, 24, False)


def test_refuse_shifted_or_duplicate_cities():
    w = {
        "origin": "2013-05-12",
        "reference_month": "2013-03",
        "target_month": "2013-11",
        "issued_on": "2013-05-12",
        "cities": {"a": {}},
    }
    pane = {"initial": {"windows": [w]}}
    with pytest.raises(ValueError, match="overlapping"):
        join({"a": pane, "b": pane}, "initial")
    with pytest.raises(ValueError, match="misaligned"):
        join(
            {
                "a": pane,
                "b": {"initial": {"windows": [{**w, "issued_on": "2013-05-13"}]}},
            },
            "initial",
        )
