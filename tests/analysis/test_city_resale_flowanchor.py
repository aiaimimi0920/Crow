import pytest

from scripts.analysis.city_resale_flowanchor import choose, placebo


def test_same_price_revision_changes_only_confirmed_subset():
    f = {"D": -1, "N": -1, "A": 2, "R": 2}
    assert choose(f, 3, 1) == {
        "N": -1,
        "D": -1,
        "A": 2,
        "B": 2,
        "P": 2,
        "Y": 3,
        "R": 3,
        "C": 3,
        "H": -1,
    }
    for old in (0, -3):
        q = choose(f, old, 1)
        assert q["H"] == 2
        assert q["B"] == q["P"] == q["Y"] == -1
    q = choose({**f, "A": -1}, 3, 0)
    assert q["B"] == q["C"] == -1 and q["P"] == 2
    with pytest.raises(ValueError, match="unmatched"):
        choose({**f, "A": -1}, 3, 1)


def test_same_vintage_without_prior_initial_support():
    f = dict.fromkeys("DNAR", -1)
    q = choose(f, 2, 1)
    assert q["Y"] == q["C"] == 2
    assert q["P"] == q["B"] == -1


def test_placebo_moves_whole_year_and_respects_side():
    cal = {(y, m): 0 for y in range(2014, 2026) for m in range(1, 13)}
    cal[2014, 3] = 1
    pool = [(2014, 3, 1, 1), (2014, 3, -1, 1), (2014, 6, 1, -1), (2025, 3, 1, -1)]
    z = placebo(cal, pool)
    assert z["expected"] == 0 and z["eligible"] == 4
    assert [r["net"] for r in z["rotations"]] == [1, -1] + [0] * 10
    assert z["rotations"][2]["per_action"] is None
    cal.pop((2021, 3))
    with pytest.raises(ValueError, match="incomplete"):
        placebo(cal, pool)
