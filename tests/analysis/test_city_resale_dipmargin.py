import pytest

from scripts.analysis.city_resale_dipmargin import actions, balances, switches


def test_same_sign_history_self_exclusion_and_ties():
    pools = [{"a", "b"}, {"c", "d"}]
    seq = [
        dict(zip("abcd", v, strict=True))
        for v in [(1, 1, -1, 0), (1, 1, -1, -1), (-1, -1, 1, 1)]
    ]
    now = balances(seq, pools, "a", 1)
    assert now == [[0, 1], [1, 0]]
    assert balances(seq, pools, "a", 3) is None
    assert actions(now, None) == ""
    assert actions([[0, 0], [0, 0]], None) == "PD"
    assert actions([[1, 1], [1, 0]], [[1, 0], [0, 0]]) == "PBC"
    del seq[0]["c"]
    assert balances(seq, pools, "a", 1) is None


def test_three_recent_counts_and_clock():
    pools = [{"a"}, {"b"}]
    seq = [{"a": 1, "b": b} for b in (-1, -1, 1, 1, -1)]
    assert balances(seq, pools, "a", 3) == [[0, 0], [1, 1]]
    first = ("2020-06-12", "2020-06-12", {"a": {"R": 1}})
    with pytest.raises(ValueError, match="order"):
        switches({"initial": [first], "revision": [first]}, pools)
