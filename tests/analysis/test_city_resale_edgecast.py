from scripts.analysis.city_resale_edgecast import attribution, choose, outside, switched


def test_strict_opposition_and_minimum_after_removing_target():
    assert not switched((3, 3)) and not switched((2, 4))
    assert switched((3, 4))
    pools = [set("abcd"), set("efgh")]
    votes = {k: (1, -1) for k in "abcdefgh"}
    votes["a"] = (1, 1)
    assert choose(votes, pools, "a", 1) == {"counts": [[3, 3], [4, 4]], "actions": "CD"}
    votes["x"] = (1, 1)
    assert choose(votes, pools, "x", 1)["actions"] == "PBCD"
    assert choose(votes, pools, "b", 1) is None
    assert choose(votes, pools, "x", -1) is None


def test_downward_vote_can_switch_up_but_mismatched_starts_never_vote():
    pools = [set("abcd"), set("efgh")]
    votes = {k: (-1, 1) for k in "abcdefgh"}
    votes.update(x=(-1, -1), a=(1, 1), e=(-1, 0), f=(-1, -1))
    assert choose(votes, pools, "x", -1) == {"counts": [[3, 3], [2, 4]], "actions": "D"}


def test_attribution_uses_last_loss_not_first_and_signed_differences():
    x = attribution([{"bulls": "SUQ", "truth": -1}, {"bulls": "VL", "truth": 1}])
    assert x["last"] == {"T": [1, 1]}
    assert x["edges"]["V"] == [0, 2]
    assert x["edges"]["U"] == [0, -2]
    assert sum(v[1] for v in x["edges"].values()) == 2


def test_purge_intersecting_targets_not_just_issue_years():
    for m in ("2013-08", "2015-05", "2020-08", "2022-05", "2022-12", "2024-01"):
        assert not outside(m + "-12")
    for m in ("2013-07", "2015-06", "2020-07", "2022-06", "2022-11", "2024-02"):
        assert outside(m + "-12")
