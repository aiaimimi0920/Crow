import pytest

from scripts.analysis.city_resale_fernclock import forecast, trace


def test_only_the_counterpart_changes_between_votes():
    high = [[0.2, 0.5, 0.6], [0.4, 0.3, 0.7]]
    low = [[0.2, 0.6, 0.5], [0.4, 0.6, 0.5]]
    assert forecast([None, high]) == (None, "")
    assert forecast([high, low])[1] == ""
    assert forecast([low, high])[1] == "B"
    assert forecast([high, high])[1] == "PBCD"


def test_pairwise_trace_uses_same_outcome_at_every_step():
    r = {"origin": "x", "city": "a"}
    pairs = [{**r, "risks": [0.1, 0.7, 0.5, 0.6]}]
    assert (
        trace(pairs, [{**r, "net": -1, "adverse": -1}])["steps"]
        == [[0, 0, 0], [1, -1, -1]] * 2
    )
    with pytest.raises(KeyError):
        trace(pairs, [])
