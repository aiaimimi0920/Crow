from datetime import date

from scripts.analysis.city_resale_banklead import flags, groups, outside, snapshot


def test_symmetric_and_ambiguous():
    for h in (1, -1):
        assert flags([-h, h, h, h], h) == "PBC"
        assert flags([-h, 0, h, h], h) == "B"
        assert flags([-h, h, -h, -h], h) == "CD"
        assert not flags([0, h, h, h], h)
        assert not flags([-h, 0, 0, h], h)


def test_release_delay_invalid_scope_and_rounding():
    t = date(2021, 6, 1)
    at = date(2021, 6, 12)
    book = {
        date(y, m, 1): {
            "available": f"{y}-06-0{m}",
            "status": "ok",
            "scope": "CNY",
            "total": 1000 + (y == 2021),
            "a": 1000,
        }
        for m in (4, 5)
        for y in range(2019, 2022)
    }

    def state(delay=0):
        return snapshot(book, t, at, delay, False)

    assert state()["ratio_votes"] == [0] * 4
    book[date(2021, 5, 1)]["status"] = "invalid"
    assert state()["state"] == "invalid"
    assert state(7)["month"] == "2021-04"
    book[date(2019, 4, 1)]["scope"] = "mixed"
    assert state(7)["state"] == "currency"
    assert state(8)["state"] == "unavailable"
    assert (
        snapshot(
            {date(2025, 1, 1): {"available": "2025-02-01"}},
            date(2025, 2, 1),
            date(2025, 2, 12),
            0,
            True,
        )["state"]
        == "break"
    )


def test_repeated_same_report_counts_once_and_purge_is_inclusive():
    r = {"city": "宜昌", "province": "湖北", "month": "2021-04", "h": 1, "net": -1}
    rows = [r, dict(r, city="武汉", net=1), dict(r, h=-1)]
    assert groups(rows) == {"groups": 2, "wins": 0, "losses": 1, "net": -1}
    for t in ("2017-09", "2018-08", "2020-12", "2021-11"):
        assert not outside({"origin": t})
    assert outside({"origin": "2021-12"})
    assert not outside({"origin": "2022-06", "annual": {"suspect": True}})
