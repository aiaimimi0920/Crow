import pytest

from scripts.analysis.city_resale_stockdrain import decide, hindsight, match
from scripts.analysis.run_city_resale_stockdrain_source import aligned, changes
from scripts.analysis.run_city_resale_turnspan_source import HEADER


def test_wow_not_yoy():
    text = (
        "二手房成交明细 " + HEADER + "\n北京 33.8 35% -23% 103.5 -29% 1,814 17%\n来源"
    )
    assert changes(text, {"北京": [338, -23, 1814, 17]}) == {"北京": 35}
    with pytest.raises(ValueError):
        changes(text, {"北京": [338, 35, 1814, 17]})
    r = {"source": "GJ", "sha256": "ok", "code": "1"}
    for f in ({**r, "sha256": "bad"}, {**r, "code": "2"}):
        with pytest.raises(ValueError):
            list(aligned([r], [f]))


def test_match_positive_only():
    a = {"source": "GJ", "cities": {"北京": [200, -1]}}
    b: dict = {"source": "GJ", "cities": {"北京": [198, None]}}
    w = {"a": a, "b": b}
    inv = {"valid": True, "source": "GJ"}
    assert match(w, "ab", "北京", inv) == [200, 198, None]
    assert match(w, "ab", "杭州", inv) is None
    b["cities"]["北京"][0] = 0
    assert match(w, "ab", "北京", inv) is None
    with pytest.raises(ValueError):
        match(w, "ab", "北京", {**inv, "source": "BOC"})


@pytest.mark.parametrize("h", [-1, 1])
def test_demand_and_supply(h):
    inv = {"old": [100, 1, 120 - h], "now": [100 - 2 * h, 1, 120 + h], "valid": True}
    flow = [200, 200 - 2 * h, -h]
    assert decide(h, inv, flow) == "PABCD"
    assert decide(h, inv, [200, 200 - h, -h]) == "A"
    assert decide(h, inv, None) == "A"
    for wow in (None, 0, h):
        assert decide(h, inv, [*flow[:2], wow]) == "PABC"
    assert decide(0, inv, flow) == ""
    assert decide(h, {**inv, "valid": False}, flow) == ""
    assert decide(h, {**inv, "old": [100 - h, 1, 120 - h]}, flow) == "B"
    assert decide(h, {**inv, "old": [100, 1, 120]}, flow) == ""


def test_hindsight_strict_bound_includes_abstention_and_endpoints():
    def cell(a, b, y):
        return {
            "flags": "C",
            "inventory": {"old": [0, 0, a], "now": [0, 0, b]},
            "forecast_sign": {"J": 1},
            "observed_sign": y,
        }

    assert hindsight([]) == hindsight([cell(1, 5, 1)]) == 0
    assert hindsight([cell(1, 3, -1), cell(2, 5, -1)]) == 1
    assert hindsight([cell(1, 5, -1), cell(1, 3, 1), cell(2, 5, 1)]) == 1
