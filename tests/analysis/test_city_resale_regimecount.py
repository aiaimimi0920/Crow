import pytest

from scripts.analysis import city_resale_regimecount as rc


def test_flat_not_rising_and_product_not_majority():
    assert rc.tests(True, [1001, 1001, 997]) == (True, False, False, True, False)
    assert rc.tests(False, [1000, 999, 1002]) == (False, True, True, False, False)
    assert rc.tests(False, [1001] * 3) == (False, True, True, True, True)
    assert rc.tests(True, [1000] * 3) == (True, False, False, False, False)


def test_remove_target_only_in_own_pool():
    pools = [set("abcd"), set("efg")]
    votes = {k: [True] * 5 for k in "abcdefg"}
    assert rc.counts(pools, votes, "a") == [[3, 3]] * 5
    assert rc.counts(pools, votes, "g") == [[4, 2]] * 5


def row(t, k, x, y, sign, flags=""):
    return t, k, {"counts": [[x, y]], "observed_sign": sign, "flags": flags}


def test_two_thresholds_can_outperform_either_and_diagonal():
    rows = [
        row("2022", "a", 2, 5, -1),
        row("2022", "b", 1, 6, 1),
        row("2022", "c", 3, 4, 1),
    ]
    assert rc.bounds(rows) == {
        "eligible": 3,
        "unfiltered": -1,
        "joint_only": 0,
        "market16_only": 0,
        "equal": 0,
        "free": 1,
        "fixed": -1,
    }
    assert rc.bounds([row("2022", "c", 52, 15, 1)])["free"] == 0


def test_date_exclusions_and_exclusive_actions():
    seq = [
        {"origin": t, "cities": {k: r}}
        for t, k, r in [
            row("2014-05", "北京", 3, 3, -1, "P"),
            row("2021-01", "北京", 5, 4, -1, "PA"),
            row("2022-06", "北京", 2, 3, 1, "A"),
        ]
    ]
    a = rc.audit(seq, ["北京"])
    assert a["all"]["fixed"] == 2
    assert a["rest"]["unfiltered"] == -1
    assert a["rest_without_beijing"]["eligible"] == 0
    assert a["exclusive"]["P-A"]["origins"] == {"2014-05": {"北京": 1}}
    assert a["exclusive"]["A-P"]["lost"] == 1


def test_mismatched_clocks_rejected():
    g = {"groups": {"joint": [], "market16": []}, "windows": [{"origin": "x"}]}
    with pytest.raises(ValueError, match="different model dates"):
        rc.replay(g, {**g, "windows": [{"origin": "y"}]}, {}, 2)
