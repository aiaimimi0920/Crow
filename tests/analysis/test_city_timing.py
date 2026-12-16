from datetime import date, timedelta

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_timing import baseline, decide, eligible, replay
from scripts.analysis.city_timing_source import GROUPS, NEW, select
from scripts.analysis.run_city_timing import summary
from scripts.analysis.verify_city_timing import local
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def test_gap_stress_preserves_the_fallback_and_links_the_unknown_peer_sign():
    cities = list(GROUPS["jiangsu_anhui"])
    rows = [
        {
            "city_indices": dict.fromkeys(cities, 100.2),
            "bands": {
                b: dict.fromkeys(cities, x)
                for b, x in zip(BANDS, (99, 101, 101), strict=True)
            },
        }
        for _ in range(3)
    ]
    for r in rows[1:]:
        r["bands"][BANDS[-1]]["徐州"] = None
    for k in ("无锡", "扬州"):
        rows[-1]["bands"][BANDS[-1]][k] = 99.5
    assert local(rows, 2, cities, "无锡", None)[0] > 0
    # A second declining peer reverses the otherwise positive large-size trend.
    assert local(rows, 2, cities, "无锡", (1, -1, 0, 0, 0))[0] < 0
    assert local(rows, 2, cities, "无锡", (1, 1, 0, 0, 0))[0] > 0
    assert local(rows, 2, cities, "徐州", (1, 1, -1, 0, 0))[0] < 0
    assert local(rows, 2, cities, "徐州", (1, 1, 1, 0, 0))[0] > 0


def month(i):
    return add_months(date(2013, 1, 1), i)


def fixture(cities, n, value=99.9):
    return {
        month(i): (month(i + 1).replace(day=16), dict.fromkeys(cities, value))
        for i in range(n)
    }


def test_select_checks_both_sides_and_never_numbers_untraded_cells():
    names = {"Wuxi": "无锡", "Xuzhou": "徐州"}
    part = [["Xuzhou", "101", "91", "Wuxi", "99", "88"]]
    assert select([(part, 3)], names, False, False) == {"无锡": 99, "徐州": 101}
    with pytest.raises(ValueError, match="duplicate"):
        select([(part * 2, 3)], names, False, True)
    with pytest.raises(ValueError, match="reserved"):
        select([(part, 3)], {"Wuxi": HOLDOUT_CITIES[0]}, False, False)
    part[0][1] = "--"
    with pytest.raises(ValueError, match="index"):
        select([(part, 3)], names, False, True)
    bands = [(["Xuzhou", "100", "--", "98"],)]
    data = [(bands[0], 1)]
    with pytest.raises(ValueError, match="index"):
        select(data, {"Xuzhou": "徐州"}, True, False)
    assert select(data, {"Xuzhou": "徐州"}, True, True)[BANDS[1]]["徐州"] is None


@pytest.mark.parametrize(("stage", "n"), [("initial", 54), ("revision", 53)])
def test_eligibility_uses_only_known_calendar_and_no_market_values(stage, n):
    ref = fixture((), n)
    at = month(n + 1).replace(day=16)
    assert not eligible(ref, stage, month(n - 1), at)
    ref[month(n)] = (at, {})
    assert not eligible(ref, stage, month(n), at - timedelta(days=1))
    assert eligible(ref, stage, month(n), at)
    ref[month(0)] = (at, {})
    with pytest.raises(ValueError, match="features"):
        eligible(ref, stage, month(n), at)


def test_absent_split_disables_only_one_group_while_retaining_all_cities():
    prices = fixture(NEW, 4, 100.2)
    bands = {b: fixture(NEW, 4, 99.5) for b in BANDS}
    info = {
        "origin": "2013-05-12",
        "issued_on": "2013-05-12",
        "reference_month": "2013-03",
        "target_month": "2013-11",
    }
    full = baseline((prices, bands), "initial", info)
    assert not full["incomplete"]
    assert all(c["u"] < 0 for c in full["cities"].values())
    del bands[BANDS[2]][month(1)][1]["徐州"]
    call = baseline((prices, bands), "initial", info)
    assert call["incomplete"] == ["jiangsu_anhui"]
    assert call["cities"].keys() == set(NEW)
    assert all(call["cities"][k]["u"] > 0 for k in GROUPS["jiangsu_anhui"])
    assert all(
        call["cities"][k] == full["cities"][k] for k in GROUPS["guangdong_hainan"]
    )
    prices[month(3)][1]["徐州"] = 300
    assert baseline((prices, bands), "initial", info) == call


def test_net_and_strict_rules_crossed_with_both_start_dates():
    net = {"up": 5, "down": 6, "flat": 5}
    assert decide(1, True, net, False)["forecast_pct"] == {
        "U": 1,
        "F": 1,
        "A": -0.5,
        "S": 1,
        "T": 1,
    }
    assert decide(1, True, net, True)["forecast_sign"] == {
        "U": 1,
        "F": 1,
        "A": -1,
        "S": -1,
        "T": 1,
    }
    strong = {"up": 11, "down": 5, "flat": 0}
    assert decide(-1, True, strong, True)["forecast_pct"]["T"] == 0.5
    for risk, basket in (
        (True, None),
        (False, strong),
        (True, {"up": 8, "down": 8, "flat": 0}),
    ):
        assert set(decide(-1, risk, basket, True)["forecast_pct"].values()) == {-1}
    assert set(decide(0, None, strong, True)["forecast_pct"].values()) == {0}


def test_before_and_after_start_paired_metrics_and_bad_frozen_inputs():
    ref = fixture(BASKET, 80)
    prior = []
    for i in range(42, 66):
        day = str(month(i + 2).replace(day=12))
        warm = i >= 54
        c = {
            "forecast_pct": {"U": 1, "F": -0.5, "S": -0.5 if warm else 1},
            "observed_sign": -1,
            "observed_pct": -1,
            "high_risk": True,
        }
        prior.append(
            {
                "origin": day,
                "issued_on": day,
                "reference_month": str(month(i))[:7],
                "target_month": str(month(i + 8))[:7],
                "label_ready": str(month(i + 9).replace(day=16)),
                "fit": {} if warm else None,
                "cities": {"a": c},
            }
        )
    stats = summary(replay(ref, "initial", prior))
    assert stats["pairs"]["A-F"]["net"] == 0
    assert stats["pairs"]["S-A"]["net"] == -12
    assert stats["intervals"][24]["T-F"]["hit_delta_pp"] == [-50, -50]
    prior[0]["cities"]["a"]["forecast_pct"]["S"] = -0.5
    with pytest.raises(ValueError, match="frozen"):
        replay(ref, "initial", prior)
    prior[0]["fit"] = {}
    with pytest.raises(ValueError, match="timing"):
        replay(ref, "initial", prior)
