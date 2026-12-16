from datetime import date

import pytest

from scripts.analysis.city_resale_provincesave import (
    attach,
    flags,
    load,
    overlay,
    snapshot,
    strict,
)
from scripts.analysis.run_city_resale_provincesave import province


def test_bind_exact_vintage():
    with pytest.raises(ValueError, match="different report"):
        attach({}, b"province,month,deposits,all_deposits,sha256\na,2018-08,1,2,abc\n")
    books = load()
    assert sum(r["status"] == "ok" for b in books.values() for r in b.values()) == 398
    r = books["浙江"][date(2018, 8, 1)]
    assert (r["d"], r["a"], r["status"]) == (4403808, 1139581, "invalid_deposits")


def test_same_day_is_excluded_and_invalid_is_not_skipped():
    book = load()["湖北"]
    end = date(2021, 4, 1)
    book[end]["available"] = "2021-05-12"
    assert snapshot(book, "2021-05-12", "2021-05-12")["lag"] == 2
    book[end]["status"] = "invalid_deposits"
    r = snapshot(book, "2021-05-12", "2021-05-13")
    assert r == {"state": "invalid", "month": "2021-04", "lag": 1}
    assert snapshot(book, "2023-04-12", "2023-04-30")["state"] == "scope"


def test_adverse_rounding_including_exact_equality():
    pts = [{"d": 1000, "a": 2000, "household": 500, "total": 2000} for _ in range(4)]
    pts[0].update(d=1020, household=480)
    assert not strict(pts, "d", 1)
    assert not strict(pts, "household", -1)
    pts[0].update(d=1021, household=479)
    f = flags(pts)
    assert f["P"] and not f["S"]
    pts[0].update(d=1100, household=400)
    assert all(flags(pts).values())


def test_no_changing_nonbullish_or_uncovered():
    info = {"state": "ok", "flags": dict.fromkeys("PDCSRU", True)}
    for l, t, r in [
        (1, [1000, 1010], info),
        (1, [1001, 1000], info),
        (0, [1010, 1010], info),
        (-2, [1010, 1010], info),
        (1, [1010, 1010], {"state": "gap"}),
    ]:
        out, _, ok = overlay(l, t, r)
        assert not ok and set(out.values()) == {l}
    out, _, ok = overlay(2, [1001, 1001], info)
    assert ok and out["P"] == -1 and out["H"] == 1


def test_shared_provincial_month_is_not_a_city_oracle():
    cell = {
        "bull": True,
        "eligible": True,
        "observed_sign": 1,
        "state": "ok",
        "forecast_sign": {"P": 1, "L": 1},
    }
    rows = [
        {
            "reports": {"湖北": {"month": "2021-04"}},
            "cities": {"武汉": cell, "宜昌": {**cell, "observed_sign": -1}},
        }
    ]
    z = province(rows, "湖北")
    assert z["misses"] == {"ok": 1}
    assert z["reports"] == 1 and z["batch_ceiling"] == 0
