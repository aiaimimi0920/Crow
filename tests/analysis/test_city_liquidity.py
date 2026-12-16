from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.city_liquidity import attach, calendar, estimate, impulse, predict
from scripts.analysis.city_liquidity_metrics import episodes, spells, zones
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2024, 10, 12)
AS_OF = date(2026, 12, 12)


def _money():
    out = []
    for i in range(-7, 1):
        m = add_months(DAY.replace(day=1), i)
        pub = add_months(m, 1).replace(day=11)
        out.append(
            {
                "observation_month": str(m)[:7],
                "published_at": str(pub) + "T11:00:00+08:00",
                "input_available_at": str(AS_OF) + "T19:00:00+08:00",
                "m1": {"tenths_pp": -20 if i <= -4 else 30, "step_tenths_pp": 1},
                "m2": {"tenths_pp": 80, "step_tenths_pp": 1},
            }
        )
    return out


def _prices():
    rows = []
    for i in range(-7, 0):
        m = add_months(DAY.replace(day=1), i)
        pub = add_months(m, 1).replace(day=16)
        idx = 99 if i <= -5 else 99.8
        rows.append(
            Bulletin(Release(m, AS_OF, dict.fromkeys(TRAIN_CITIES, idx), False), pub)
        )
    return rows


def test_newer_info_not_yet_visible_in_prices():
    rows = _prices()
    money = _money()
    first = predict(
        rows, calendar(money, AS_OF, "publication_proxy"), DAY, "publication_proxy"
    )
    assert first["money"]["month"] == "2024-09" and first["newer"]
    assert first["last_observation"] == "2024-08"
    assert first["money"]["change_pp"] == 5 and first["money"]["radius_pp"] == 0.2
    assert first["cities"]["北京"]["switch"]
    assert first["cities"]["北京"]["forecast_sign"]["candidate"] == 1
    money[-1]["m1"]["tenths_pp"] = -900
    rows[-1].release.indices.update(dict.fromkeys(TRAIN_CITIES, 108.0))
    assert (
        predict(
            rows, calendar(money, AS_OF, "publication_proxy"), DAY, "publication_proxy"
        )
        == first
    )


def test_clocks_late_release_or_missing_history():
    money = _money()
    assert impulse(calendar(money, AS_OF, "retrieval"), DAY)["state"] == "unavailable"
    money[-2]["published_at"] = "2024-10-12T17:00:00+00:00"
    cal = calendar(money, AS_OF, "publication_proxy")
    assert impulse(cal, DAY)["month"] == "2024-08"
    assert impulse(cal, DAY.replace(day=13))["month"] == "2024-09"
    assert (
        impulse(calendar(money[2:], AS_OF, "publication_proxy"), DAY)["state"]
        == "incomplete"
    )
    assert impulse(cal, date(2025, 2, 12))["state"] == "stale"
    with pytest.raises(ValueError, match="nonconsecutive"):
        calendar(money[:3] + money[4:], AS_OF, "publication_proxy")
    with pytest.raises(ValueError, match="history"):
        predict(_prices(), cal, DAY, "retrieval")


@pytest.mark.parametrize(
    "cut", ["2011-10", "2015-01", "2018-01", "2022-12", "2023-01", "2025-01"]
)
def test_scope_changes_block_spread(cut):
    m = date.fromisoformat(cut + "-01")
    data = {add_months(m, i): (add_months(m, i + 1), i * 20, 2) for i in range(-5, 7)}
    assert impulse(data, add_months(m, 1))["state"] == "scope_break"
    assert impulse(data, add_months(m, 7))["state"] == "usable"


def test_exact_half_tick_and_displayed_integer_precision():
    data = calendar(_money(), AS_OF, "publication_proxy")
    for m, (v, _, width) in list(data.items()):
        data[m] = (v, 2 if m.month >= 7 else 0, width)
    assert impulse(data, DAY)["state"] == "rounding"
    data[date(2024, 9, 1)] = (DAY, 3, 2)
    assert impulse(data, DAY)["sign"] == 1
    data[date(2024, 9, 1)] = (DAY, 3, 11)
    assert impulse(data, DAY)["state"] == "rounding"


def test_only_same_sign_slowdown_and_opposite_signal_flip():
    assert estimate(1, 2, 101, -1)["forecast_pct"]["candidate"] == -0.5
    assert estimate(-1, -2, 99, 1)["forecast_pct"]["candidate"] == 0.5
    for a, b, signal in [
        (1, 2, 0),
        (1, 2, 1),
        (1, -2, -1),
        (0, 1, -1),
        (1, 1, -1),
        (1, 1.000000000001, -1),
    ]:
        assert estimate(a, b, 100, signal)["forecast_pct"]["candidate"] == a


def test_frozen_alignment_is_separate_from_predictor():
    pred = predict(
        _prices(),
        calendar(_money(), AS_OF, "publication_proxy"),
        DAY,
        "publication_proxy",
    )
    old = deepcopy(pred)
    old.update(origin=str(DAY), target_month="2025-04")
    for c in old["cities"].values():
        c.update(observed_pct=1.0, observed_sign=1)
    assert attach(deepcopy(pred), old)["cities"]["北京"]["observed_sign"] == 1
    with pytest.raises(ValueError, match="observation"):
        attach(deepcopy(pred), old, forward=True)
    old["cities"]["北京"]["forecast_pct"]["pivot"] = 7
    with pytest.raises(ValueError, match="baseline"):
        attach(deepcopy(pred), old)


def test_overlapping_turns_and_left_boundary():
    rows = [
        {"observed_sign": s, "forecast_sign": {"initial": 1}}
        for s in [-1] * 4 + [1, -1] + [1] * 7
    ]
    assert zones(rows) == ["unknown"] * 4 + ["turn"] * 8 + ["outside"]
    assert spells(rows, "initial") == {
        "wrong": 5,
        "runs": 2,
        "longest": 4,
        "long_runs": 1,
        "long_errors": 4,
    }
    assert zones(rows[:1] * 7) == ["unknown"] * 6 + ["outside"]
    with pytest.raises(ValueError, match="gap"):
        episodes([{"origin": "2017-01-12"}, {"origin": "2017-08-12"}])
