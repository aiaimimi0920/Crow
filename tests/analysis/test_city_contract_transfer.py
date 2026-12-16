from datetime import date

import pytest

from scripts.analysis.run_city_contract_transfer import days, decide, evaluate, growth


def test_cutoff_known_later_and_month_boundaries():
    records = {
        date(2024, i, 1): [{"units": 100, "public_by_day": "2024-07-11"}]
        for i in range(1, 7)
    }
    records[date(2024, 6, 1)][0].update(units=110, verification="indexed")
    assert growth(records, "2024-07-12") == {
        "before": [300, 300, 61],
        "after": [310, 310, 62],
        "normalized": True,
        "raw": True,
    }
    assert growth(records, "2024-07-12", True) is None
    assert growth(records, "2024-07-11") is None
    with pytest.raises(ValueError, match="calendar"):
        days(date(2022, 12, 1), "2023-01-12")


def test_no_cross_city_borrowing_and_spacing():
    f = dict.fromkeys("UQTDZB", -2)
    q = {"normalized": True, "raw": False}
    group = {"北京": q, "深圳": None}
    assert decide(f, "深圳", group, None)["forecast_pct"]["B"] == -2
    cell = decide(f, "北京", group, None)
    assert [cell["forecast_pct"][k] for k in "BMN"] == [1, -2, -2]
    assert cell["direct_pct"] == -2
    group["深圳"] = q
    assert decide(f, "北京", group, q)["forecast_pct"]["N"] == 1
    ws = [
        {"cities": {"北京": {**cell, "observed_sign": 1, "observed_pct": 1}}}
        for _ in range(7)
    ]
    r = evaluate(ws, "北京")
    assert r["separate"]["net"] == 2 and r["changes"]["B"]["net"] == 7
