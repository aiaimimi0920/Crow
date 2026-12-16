import pytest

from scripts.analysis.run_city_inventory_precision import decide, votes


def test_strict_quarter_and_new_home_bounds():
    with pytest.raises(ValueError):
        votes([1000] * 5, -2)
    assert votes([1000] * 3 + [999] * 3, -2) == [False, True, True]
    assert votes([1000] * 3 + [998] * 3, -1) == [False, True, True]
    assert votes([1000] * 3 + [998] * 3, -2) == [True] * 3
    assert votes([1000] * 6, 0) == [False, False, True]
    assert votes([1000] * 6, 1) == [False] * 3


def test_nested_confirmations():
    f = dict.fromkeys("UQTDZB", 2)
    prior = dict.fromkeys("XBMN", 2)
    yes = [True] * 3
    no = [False] * 3

    def call(
        last=999, local=yes, peers=None, gap=2, funds=False, alerted=True, credit=0
    ):
        old = {**f, "X": 2, "N": -1 if funds else 2, "B": -1 if alerted else 2}
        earlier = {**prior, "M": old["N"], "B": old["N"]}
        r = decide(
            f,
            old,
            earlier,
            last,
            local,
            peers if peers is not None else [yes] * 3 + [no],
            gap,
            funds,
            credit,
        )
        return [r["forecast_pct"][j] for j in "BNM"], r["reasons"]

    assert call() == ([-1] * 3, [])
    assert call(1000) == ([2, -1, -1], ["flat"])
    assert call(local=[False, False, True], alerted=False) == ([2, 2, -1], ["local"])
    assert call(peers=[yes, yes, [False, True, True], no]) == ([2, -1, -1], ["peers"])
    assert call(peers=[], alerted=False) == ([2] * 3, [])
    assert call(gap=1, alerted=False) == ([2] * 3, [])
    assert call(1000, no, [], None, True) == ([2, -1, -1], ["flat"])
    assert call(999, no, [], -2, True, False, 1) == ([2] * 3, [])
    with pytest.raises(ValueError):
        call(last=1001)
    with pytest.raises(ValueError):
        call(local=[True, False, True], alerted=False)
