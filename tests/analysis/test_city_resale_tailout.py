import pytest

from scripts.analysis.city_resale_tailout import (
    ceiling,
    decision,
    direction_bound,
    period,
)


@pytest.mark.parametrize(
    "month,part",
    [
        ("2022-11", "before"),
        ("2022-12", "overlap"),
        ("2024-01", "overlap"),
        ("2024-02", "after"),
    ],
)
def test_target_overlap_not_just_issue_date(month, part):
    assert period(month + "-12") == part


def test_equal_quorum_and_half_cell_checks():
    pools = [set("abcde"), set("fghi")]
    signs = dict.fromkeys("abcdefghi", -1)
    signs["a"] = 1
    years = set("abcdefghi")
    assert decision("a", pools, signs, years, True)["actions"] == "PBCD"
    signs["b"] = 0
    assert decision("a", pools, signs, years, True)["actions"] == "PBD"
    assert decision("a", pools, signs, None, True)["actions"] == "B"
    assert decision("a", pools, signs, set("bfgh"), True)["actions"] == "B"
    signs["c"] = 0
    assert decision("a", pools, signs, years, True) is None
    assert not direction_bound([1000] * 11 + [999], -1)
    assert direction_bound([998] * 12, -1)
    assert direction_bound([1001] * 3, 1)


def test_ceiling_has_one_shared_threshold_no_split_ties_and_no_overlap():
    row = {
        "origin": "2021-10-12",
        "votes": [[3, 4], [12, 16]],
        "net": 1,
        "actions": "PB",
    }
    tie = dict(row, net=-1, votes=[[6, 8], [15, 16]])
    lo = dict(row, votes=[[2, 3], [11, 16]])
    assert ceiling([[row, tie, dict(row, origin="2023-05-12")]])["best_min_net"] == 0
    assert ceiling([[row, dict(lo, net=-1)], [lo]])["best_min_net"] == 0
    assert ceiling([[row, tie, lo], [row]])["best_min_net"] == 1
