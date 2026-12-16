from datetime import date, timedelta

import pytest

from scripts.analysis import city_resale_volpair as vp
from src.analysis.six_month.contracts import add_months


def sample():
    m = date(2024, 1, 1)
    data, cal, ws = {}, {}, []
    for i in range(9):
        x = add_months(m, i)
        nxt = add_months(x, 1)
        data[x] = [vp.Record(x, nxt - timedelta(days=1), nxt, 100 + i * 30)]
        cal[x] = (nxt.replace(day=17), {"北京": 999})
        if i >= 6:
            ws.append({"origin": str(x.replace(day=12))})
    return data, cal, ws


def test_seven_months_not_twelve():
    d, c, w = sample()
    rows = vp.scan(w, c, "北京", d)
    assert [r["double"] for r in rows] == [False, True, True]
    loss = vp.losses(d, *rows[:2])
    assert len(loss) == 7 and all(
        z["month_lost"] and z["records"][0][2] for z in loss.values()
    )
    d[date(2024, 3, 1)] *= 2
    assert not any(v[2] for v in vp.losses(d, *rows[:2])["2024-03"]["records"])


def test_late_previous_not_rewritten():
    d, c, w = sample()
    m = date(2024, 6, 1)
    d[m] = [vp.Record(m, date(2024, 6, 30), date(2024, 7, 12), 250)]
    a, b, _ = vp.scan(w, c, "北京", d)
    assert a["volume"] is None and b["V"] and not b["double"] and not b["single"]


def test_bands_and_timing():
    for g in (-307, 28, 278):
        lo, hi = vp.inferred(6162, g)
        assert [
            x for x in range(1, 10000) if abs(6162000 - (1000 + g) * x) <= x
        ] == list(range(lo, hi + 1))
    rows = vp.articles()
    d = vp.extend({}, rows, True)
    assert len(d[date(2017, 9, 1)]) == 4
    assert min(v.public for v in d[date(2017, 9, 1)]) == date(2017, 11, 2)
    assert date(2017, 9, 1) not in vp.extend({}, rows)


def test_conflict_blocks_and_no_future_price():
    d, c, w = sample()
    m = date(2024, 6, 1)
    d[m].append(vp.Record(m, date(2024, 6, 30), date(2024, 7, 2), 1))
    a = vp.scan(w, c, "北京", d)[0]
    assert not a["S"] and a["volume"]["pairs"][-1] == 0
    c[m] = (date(2024, 8, 12), {"北京": 999})
    with pytest.raises(ValueError, match="late price"):
        vp.scan(w, c, "北京", d)


def test_lifetime_and_price_only():
    d, c, w = sample()
    del d[date(2024, 8, 1)]
    _a, b, z = rows = vp.scan(w, c, "北京", d)
    assert b["double"] and not z["V"]
    assert set(vp.actions(rows, 2, date(2024, 8, 1))) == set("PBCD")
    assert vp.actions(rows, 2, date(2024, 9, 1)) == "D"
    assert "A" in vp.actions(rows, 1, date(2024, 7, 1))
    assert "P" not in vp.actions(rows, 0, date(2024, 6, 1))
    with pytest.raises(ValueError, match="missing origin"):
        vp.scan(w[::2], c, "北京", d)
