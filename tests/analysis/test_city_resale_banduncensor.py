import pytest

from scripts.analysis.city_resale_bandduel import design as old
from scripts.analysis.city_resale_banduncensor import Pool, decisions, design
from scripts.analysis.city_resale_callpair import Call


def test_missing_size_is_not_missing_direction():
    x, y = Call(3, None, None), Call(-1, None, {"G": True})
    z = Call(0, None, None)
    pairs = {"a": (x, y), "b": (y, y), "c": (z, z)}
    assert not old(pairs)
    assert design(pairs) == {"a": [1, 1, 0.5, -0.5, 0.5]}
    pairs["a"] = (Call(3, None, {"G": True}), y)
    assert design(pairs)["a"] == old(pairs)["a"][:5]


def test_old_and_new_gates_do_not_confuse_training_and_issue():
    stale = [36, 6, 0.1, 0.2]
    fresh = [39, 3, 0.1, 0.2]
    f = decisions(3, -1, True, stale, fresh, True)
    assert f["V"] == f["K"] == -1
    assert f["J"] == f["Z"] == 0.5
    g = decisions(3, -1, True, stale, stale, False)
    assert g["J"] == g["V"] == 0.5
    assert g["K"] == g["Z"] == -1
    assert decisions(3, -1, False, stale, fresh, False)["Y"] == 3


def test_age_and_count_only_advance_on_mature_rows():
    p = Pool()
    row = [1, 1, 1, -1, 0]
    for i in range(35):
        p.add(i, [(row, [1, 2])] * 2)
    p.advance("2018-01", 35)
    assert p.signal(row) is None
    p.add(35, [(row, [1, 2])])
    with pytest.raises(ValueError):
        p.advance("2018-02", 35)
    p.advance("2018-02", 36)
    assert p.signal(row) == pytest.approx([36, 0, 1, 2])
    p.add(36, [])
    p.advance("2018-08", 42)
    assert p.signal(row) == pytest.approx([36, 6, 1, 2])
