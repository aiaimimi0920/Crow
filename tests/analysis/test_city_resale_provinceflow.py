"""Clock, unit, interval, direction and same-report regression tests."""

from datetime import date

from scripts.analysis.city_resale_provinceflow import (
    acceleration,
    decide,
    price_vote,
    read,
    signal,
    trend,
)
from scripts.analysis.city_resale_provinceflow_source import link_date, scaled, stamp
from src.analysis.six_month.contracts import add_months


def test_precision():
    points = [{"household": n, "total": 500} for n in [100, 110, 120, 132]]
    assert acceleration(points, False) == 0
    points[-1]["household"] += 1
    assert acceleration(points, False) == 1
    points[-1]["total"] = 550
    assert acceleration(points, True) == -1
    assert price_vote([990, 990, 991]) == 0
    assert price_vote([990, 989, 991]) == 1


def test_latest_release_not_same_day_and_no_leap_over_gap():
    m = date(2020, 1, 1)
    book = {
        add_months(m, -j): {
            "scope": "all",
            "status": "ok",
            "available": "2020-01-03",
            "total": 1000,
            "household": 500 - j,
        }
        for j in range(17)
    }
    book[m]["available"] = "2020-02-12"
    t = "2020-02-12"
    assert signal(book, t, t)["lag"] == 2
    assert signal(book, t, "2020-02-13")["lag"] == 1
    book[m]["status"] = "invalid"
    assert signal(book, t, "2020-02-13")["state"] == "invalid"
    book[m]["status"] = "ok"
    book[add_months(m, -8)]["scope"] = "CNY"
    assert trend(book, m, "2020-02-13")["state"] == "currency"
    assert trend({}, date(2023, 3, 1), t)["state"] == "scope"


def test_no_direction_without_agreement():
    z = {"state": "ok", "joint": -1, "prior": None, "C": -1, "Q": -1}
    assert decide(2, z, 1)["A"] == -1
    assert decide(2, z, 1)["P"] == 2
    p = decide(2, z, -1)
    assert p["P"] == p["D"] == -1 and p["H"] == 1 and p["I"] == p["R"] == 2
    assert decide(2, {**z, "prior": -1}, -1)["R"] == -1
    assert set(decide(0, z, -1).values()) == {0}
    assert set(decide(2, {"state": "gap"}, -1).values()) == {2}


def test_file_clocks_and_units():
    assert scaled("1234567", "湖南") == 12346
    assert scaled("123.455", "浙江") == 12346
    assert stamp("2022-01-31T22:00:00Z") == date(2022, 2, 1)
    assert link_date("https://example.test/2026032716422955642.pdf") == "2026-03-27"
    books = read()
    assert books["湖北"][date(2016, 2, 1)]["status"] == "unverified_table"
    assert books["浙江"][date(2019, 8, 1)]["available"] >= "2021-11-30"
    assert books["湖南"][date(2015, 5, 1)]["status"] == "http_404"
