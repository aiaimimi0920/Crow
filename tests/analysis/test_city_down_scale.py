from __future__ import annotations

import pytest

from scripts.analysis.city_down_diagnostics import intervals, month, rank
from scripts.analysis.run_city_down_scale import edition, editions, predict, replay


def test_snapshot_is_not_backdated() -> None:
    table = editions(
        dict.fromkeys(
            [
                "北京",
                "广州",
                "深圳",
                "天津",
                "重庆",
                "武汉",
                "成都",
                "沈阳",
                "西安",
                "青岛",
                "济南",
                "长沙",
            ]
        )
    )
    assert edition(table, "2018-03-13") == "unknown"
    assert edition(table, "2018-03-19") == "press"
    assert edition(table, "2021-09-16") == "press"
    assert edition(table, "2021-09-17") == "census"
    assert edition(table, "2021-09-23", True) == "press"
    assert edition(table, "2021-09-24", True) == "census"
    assert table["press"][1]["成都"] == 1 and table["census"][1]["成都"] == 2
    assert "西安" not in table["press"][1] and table["census"][1]["西安"] == 1


def cell() -> dict:
    return {
        "forecast_pct": {"I": -1, "N": -2, "B": -2},
        "forecast_sign": {"I": -1, "N": -1},
        "ticks": [1000, 998, 998, 999],
        "newhome": [None, None, 1001],
        "flip": False,
        "roll": False,
    }


def test_no_labels_needed_and_controls() -> None:
    c = cell()
    assert predict(c, c, 2, 990000000)["forecast_pct"] == {
        "I": -1,
        "N": -2,
        "B": 1,
        "M": 1,
        "A": 1,
        "W": 1,
        "H": -1,
        "prior": -2,
        "stack": 1,
    }
    assert predict(c, c, 1, 990000000)["forecast_pct"]["A"] == -2
    r = predict(c, c, 0, 990000000)["forecast_pct"]
    assert r["B"] == r["W"] == -2 and r["M"] == 1
    assert predict(c, c, -1, None)["forecast_pct"]["M"] == -2
    for key in ("I", "N"):
        other = cell()
        other["forecast_sign"][key] = 0
        assert not predict(c, other, 2, 990000000)["unanimous"]
    with pytest.raises(ValueError, match="cross section"):
        predict(c, c, 2, None)


def test_strict_boundaries() -> None:
    c = cell()
    for x in (1000, None, 999):
        c["newhome"][-1] = x
        assert not predict(c, c, 1, 990000000)["local"]
    c = cell()
    assert not predict(c, c, 2, 998 * 998 * 999)["local"]
    c["ticks"][-1] = 998
    assert not predict(c, c, 1, 990000000)["local"]


def test_no_pair_and_flat_target_do_not_count_as_false_wins() -> None:
    def entry(tier: int, x: float) -> dict:
        return {"tier": tier, "observed_sign": (x > 0) - (x < 0), "observed_pct": x}

    a = month([entry(2, 2), entry(0, -1), entry(2, 0), entry(1, 1)])
    assert (a["win"], a["loss"], a["tie"], a["above_one"]) == (2, 1, 1, 1)
    assert a["oracle_net"] == 1 and a["tier_oracle"] == 2
    b = month([entry(0, 1), entry(2, -1)])
    z = month([entry(0, -1)])
    r = rank([a, b, z])
    assert r["mean"] == 0.3125 and r["pooled"] == 0.5 and r["valid_months"] == 2
    assert month([entry(-1, 1), entry(-1, -1)])["auc"] is None
    days = [f"{y}-{m:02d}-12" for y in (2019, 2020) for m in range(1, 13)]
    assert intervals(days, [z] * 24)[12] == {"valid_draws": 0, "bounds": None}


def test_refuse_misaligned_calls_before_scoring() -> None:
    w = {
        "origin": "2021-10-12",
        "issued_on": "2021-10-20",
        "label_ready": "2022-05-17",
        "reference_month": "2021-09",
        "cities": {},
    }
    doc = {
        "publication_proxy": {},
        "groups": {},
        "extra": {"windows": [w]},
        "transfer": {
            "publication_proxy": {},
            "extra": {"windows": [{**w, "issued_on": "2021-10-21"}]},
        },
    }
    with pytest.raises(ValueError, match="unaligned"):
        replay(doc, {})
