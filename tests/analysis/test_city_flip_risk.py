from datetime import date

import pytest

from scripts.analysis.city_flip_risk import Pool, features, roll
from src.analysis.six_month.contracts import add_months


def cell(z, truth):
    return {
        "forecast_pct": dict.fromkeys("UQTDZ", z),
        "forecast_sign": {"Z": int(z > 0)},
        "observed_sign": truth,
        "old": -1,
    }


def test_bins_and_leave_one_city_out():
    assert [features(cell(v, 1))[0] for v in (0.299, 0.3, 1, 3)] == [0, 1, 2, 3]
    pool = Pool(1)
    row = {"cities": {"a": cell(1, 1), "b": cell(1, -1)}}
    for _ in range(35):
        pool.update(row, "a")
    assert pool.predict(cell(1, 1)) is None
    pool.update(row, "a")
    v = pool.predict(cell(1, 1))
    assert v and v["C"] == 37 / 38 and v["B"] > v["S"] > v["C"]
    assert pool.predict(cell(0, 1)) is None


def test_last_available_month_not_used_as_training_outcome():
    start = date(2017, 1, 1)

    def window(i):
        d = add_months(start, i)
        return {
            "origin": str(d.replace(day=12)),
            "issued_on": str(d.replace(day=12)),
            "reference_month": str(add_months(d, -2))[:7],
            "target_month": str(add_months(d, 6))[:7],
            "label_ready": str(add_months(d, 7).replace(day=16)),
            "cities": {"a": cell(1, -1), "b": cell(1, 1)},
        }

    ws = [window(i) for i in range(45)]
    out = roll(ws)
    assert out[-2]["cities"]["a"]["risk"] is None
    assert out[-1]["cities"]["a"]["risk"]["C"] == 1 / 38
    ws[36]["cities"]["b"]["observed_sign"] = -1
    assert roll(ws)[-1] == out[-1]
    ws[35]["label_ready"] = ws[-1]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        roll(ws)
