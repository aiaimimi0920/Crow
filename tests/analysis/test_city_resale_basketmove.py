from datetime import date

import pytest

from scripts.analysis.city_resale_basketmove import entry, poll, support


@pytest.mark.parametrize("s", [-1, 1])
def test_one_swinging_city_not_enough(s):
    v = [(s, s)] * 6 + [(-s, -s)] * 3 + [(-s, s)]
    actions, detail = support(v, s)
    assert (
        detail[:2] == [2, 4] and actions["L"] and not actions["A"] and not actions["B"]
    )
    more, _ = support(v + [(-s, s)], s)
    assert more["B"] and not more["C"]


def test_losing_two_thirds_is_not_gaining_a_majority():
    votes = [(-1, -1)] * 10 + [(-1, 1)] * 2 + [(1, 1)] * 4
    actions, detail = support(votes, 1)
    assert detail == [-8, -4, 12, 10, True]
    assert actions["A"] and not actions["B"]


def test_clock_and_population_enforced():
    t = {"reference_month": "2014-04", "issued_on": "2014-05-17"}
    cal = {
        date(2014, 4, 1): {
            "ticks": {k: [1004] for k in range(16)},
            "public_by_day": "2014-05-18",
        }
    }
    with pytest.raises(ValueError, match="unpublished"):
        poll(cal, t, t, {})
    w = dict(t, issued_on="2014-05-18")
    with pytest.raises(ValueError, match="unmatched"):
        poll(cal, w, w, dict.fromkeys(range(52)))


def test_timing_distinguishes_opposite_paths():
    a = {"U": 1, "Q": -1}
    b = {"U": 1, "Q": 1}
    assert entry(a, b, "Q") == "initial"
    assert entry(b, a, "Q") == "revision"
    assert entry(a, {"U": -1, "Q": 1}, "Q") == "both"
    assert entry({"U": 1, "N": 1}, {"U": 1, "N": -1}, "N") == "revision"
    with pytest.raises(ValueError, match="no change"):
        entry(b, b, "Q")
