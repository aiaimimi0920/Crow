from datetime import date
from types import SimpleNamespace

import pytest

from scripts.analysis import city_newhome_reference as source
from scripts.analysis.city_newhome_turn import (
    calls,
    conditional,
    diagnose,
    replay,
    signal,
)
from src.analysis.six_month.contracts import add_months

M = date(2020, 7, 1)
DAY = "2020-08-15"


def calendar(d):
    return {
        add_months(M, -i): {
            "public_by_day": DAY,
            "ticks": {"甲": [1000 + d, 1000 + d * (4 if i == 0 else 0)]},
        }
        for i in range(7)
    }


@pytest.mark.parametrize("d", [-1, 1])
def test_worst_case_rounding_and_base_effect(d):
    cal = calendar(d)
    f = signal(cal, M, "甲", DAY, d)
    assert calls(-2 * d, d, f, f)["B"] == d
    assert calls(-2 * d, -2 * d, f, f)["T"] == -2 * d
    assert calls(-2 * d, d, f, f)["H"] == -d
    cal[add_months(M, -3)]["ticks"]["甲"][1] = 1000 + d
    f = signal(cal, M, "甲", DAY, d)
    p = calls(-2 * d, d, f, f)
    assert f["change"] == 2 and p["D"] == d and p["A"] == p["B"] == -2 * d
    assert calls(-2 * d, d, dict(f, delta=1, change=5), f)["D"] == -2 * d
    for i in (0, 1):
        cal[add_months(M, -i)]["ticks"]["甲"][0] = 1000
    f = signal(cal, M, "甲", DAY, d)
    assert f["quarter"] < 0 and calls(-2 * d, d, f, f)["Q"] == -2 * d


def test_history_boundary_unpublished_and_holes():
    cal = calendar(1)
    assert not signal(cal, add_months(M, -1), "甲", DAY, 1)
    cal[add_months(M, -5)]["public_by_day"] = "2020-08-16"
    with pytest.raises(ValueError, match="unpublished"):
        signal(cal, M, "甲", DAY, 1)
    del cal[add_months(M, -5)]
    with pytest.raises(KeyError):
        signal(cal, M, "甲", DAY, 1)


def test_selecting_cities_not_months():
    # Draw one of three, then two of three. Both strata have two actual reversals.
    s = conditional([[(1, 1), (0, 1), (0, 0)], [(1, 1), (1, 1), (0, 0)], [(1, 0)]])
    assert s["corrected"] == 3 and s["expected"] == 2
    assert s["right_tail"] == pytest.approx(2 / 9)
    assert s["selected"] == 4 and s["informative"] == 2
    assert not conditional([])["above_expected"]


def test_replay_does_not_consult_outcomes():
    def cell(n):
        return {
            "forecast_pct": {"U": n, "N": n, "X": 1 if n < 0 else n},
            "forecast_sign": {"N": n // 2},
        }

    t = "2020-08-12"
    cells = {"甲": cell(-2), "乙": cell(2), "丙": cell(2)}
    clock = {t: {"issued_on": DAY, "reference_month": "2020-07"}}
    rows, events = replay(
        [{"origin": t, "cities": cells}],
        {"甲": 0, "乙": 0, "丙": 1},
        clock,
        calendar(1),
        calendar(1),
    )
    assert len(events) == 1
    assert rows[0]["cities"]["甲"]["forecast_pct"]["B"] == 1
    rows[0]["cities"]["甲"]["observed_sign"] = -1
    out = diagnose(rows, events)
    assert out["phases"] == [0, -1, 0, 0, 0, 0] and out["tax"][t]["down"] == -1


def test_reject_wrong_table_wrong_monthly_anchor_and_conflicting_annual(monkeypatch):
    monkeypatch.setattr(source, "BASKET", ("甲", "乙"))
    monkeypatch.setattr(
        source, "layout", lambda p, m, c, r: (0, 3) if c == "new" else None
    )
    a = [["甲", "100.0", "102.0", "乙", "100.1", "99.9"]]
    b = [["甲", "100.0", "101.0", "乙", "100.1", "99.9"]]
    page = SimpleNamespace(tables=[("other", b), ("new", a)])
    anchor = {"甲": 100, "乙": 100.1}
    assert source.extract(page, "2020-07", anchor)["甲"] == [1000, 1020]
    with pytest.raises(ValueError, match="wrong reference"):
        source.extract(page, "2020-07", dict(anchor, 乙=100))
    page.tables.append(("new", b))
    with pytest.raises(ValueError, match="inconsistent"):
        source.extract(page, "2020-07", anchor)
