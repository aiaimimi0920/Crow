import pytest

from scripts.analysis.city_resale_ceilingrank import sources, veto, witnesses
from scripts.analysis.city_resale_dominance import metrics


@pytest.mark.parametrize("s", [-1, 1])
def test_require_nonflat_absolute_trend_and_eligible_group(s):
    v = metrics([1000 + s] * 6)
    flat = metrics([1000] * 6)
    data = {"a": v * 2, "b": v * 2, "c": flat * 2, "d": v * 2}
    ids = {"a": "train", "b": "outside", "c": "train", "d": "train"}
    prior = {"a": -s, "b": -s, "c": -s, "d": s}
    assert sources(data, prior, ids, {"train"})[s] == ["a"]


def test_new_home_must_confirm_all_periods():
    a = metrics([1003] * 6)
    b = metrics([1000] * 6)
    inputs = {"a": a * 2, "b": a + b, "c": b * 2}
    assert witnesses("c", 1, inputs, ["a", "b"]) == (2, 1)
    votes = veto(1, 2, 1)
    assert votes["A"] and votes["R"] and not votes["B"]


def test_mirror_has_no_upward_veto_and_no_recursive_votes():
    assert veto(-1, 3, 2) == {"B": False, "M": True, "E": True, "A": False, "R": False}
    assert veto(1, 2, 2)["B"]
    assert not any(veto(1, 0, 0).values())
