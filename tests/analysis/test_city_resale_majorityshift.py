import pytest

from scripts.analysis.city_resale_majorityshift import veto


@pytest.mark.parametrize("s", [-1, 1])
def test_one_decisive_vote_is_not_robust(s):
    old = {0: (s, 0), 1: (s, 0), 2: (0, 0), 3: (-s, 0)}
    new = {**old, 2: (s, 0)}
    assert veto(old, new, 0, s) == {
        "B": True,
        "Y": True,
        "R": False,
        "P": False,
        "C": False,
        "H": False,
    }
    assert veto(old, new, 1, s) == veto(old, new, 0, s)
    assert not veto(old, new, 2, s)["B"]


def test_strict_switch_excludes_self_and_neutral():
    old = {i: (-1, 0) for i in range(6)}
    new = {i: (1, 1) for i in range(6)}
    assert all(veto(old, new, 0, 1).values())
    old.update({1: (0, 0), 2: (0, 0), 3: (0, 0)})
    v = veto(old, new, 0, 1)
    assert v["B"] and v["R"] and not v["P"] and not v["C"]


def test_continuing_majority_does_not_cross():
    a = {i: (1, -1) for i in range(4)}
    assert [k for k, v in veto(a, a, 0, 1).items() if v] == ["Y"]
