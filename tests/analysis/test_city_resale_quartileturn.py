import pytest

from scripts.analysis.city_resale_quartileturn import (
    actions,
    cuts,
    decide,
    quarters,
    warns,
    wave,
)


def test_strict_crossing_and_adverse_pressure():
    assert not warns(2, 1, 1)
    assert not warns(-1, -1, 1)
    assert warns(3, 1, 1) and warns(-3, -1, -1)
    values = [1001] * 3 + [1000] * 3
    assert warns(*quarters(values, 0), 1)
    assert not warns(*quarters(values, 1), 1)
    with pytest.raises(ValueError):
        quarters(values[:-1], 0)


def test_rank_shift_is_not_majority_and_not_just_median():
    assert cuts([4, 2, 1, 3]) == [3, 5, 7]
    with pytest.raises(ValueError):
        cuts([1, 2, 3])
    tied = wave([(10, -5), (10, -5), (-4, -3), (-4, -3)], 1)
    assert tied["moving"] == 2 and not tied["center"]
    mixed = wave([(10, 0)] * 3 + [(10, 20)], 1)
    assert actions(True, mixed) == "BD"
    full = wave([(10, 0)] * 4, 1)
    assert actions(True, full) == "PBCD"
    assert actions(False, full) == "C"


def test_disjoint_references_missing_city_and_no_call():
    groups = {"primary": ["x"], "other48": list("abcd"), "market16": list("efgh")}
    ticks = {k: [1004] * 3 + [1000] * 3 for k in "xabcd"}
    ticks.update({k: [1000] * 6 for k in "efgh"})

    def flags(sign, alternate=False):
        return decide(groups, ticks, {"x": sign}, False, alternate)[0]

    assert flags(1)["x"]["actions"] == "PBCD"
    assert flags(1, True)["x"]["actions"] == "D"
    assert not flags(-1) and not flags(0)
    del ticks["a"]
    assert not flags(1)
