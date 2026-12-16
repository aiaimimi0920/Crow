from datetime import date

import pytest

from scripts.analysis.city_resale_rentcpi import predict, pressures, signal
from scripts.analysis.city_resale_rentcpi_source import clocks, values


def test_direction_and_rounding():
    for d in (-1, 1):
        a = pressures({"rent": [d, 2 * d], "service": [0, 0]})
        assert a == {"P": 0, "M": d, "S": 0, "Y": d}
        b = pressures({"rent": [d, 2 * d], "service": [-d, 0]})
        assert b["P"] == d
        assert predict(-d, 1000 + d, b)["P"] == d / 2
        for year in (1000, 1000 - d):
            assert predict(-d, year, b)["P"] == -d
        assert predict(0, 1000 + d, b)["P"] == 0


def test_strict_cut_and_no_stale_fallback():
    series = {
        "2022-01": {
            "rent": [-1, -1],
            "service": [1, 1],
            "at": "2022-02-10",
            "strict": "2023-02-03",
        },
        "2022-02": {
            "rent": [1, 1],
            "service": [-1, -1],
            "at": "2022-03-12",
            "strict": "2023-02-03",
        },
    }
    w = {
        "origin": "2022-03-12",
        "reference_month": "2022-01",
        "issued_on": "2022-03-12",
    }
    y = signal(w, 2, series)
    assert y["flags"]["P"] == 0 and y["flags"]["H"] == -1 and not y["visible"]
    w.update(issued_on="2022-03-18", reference_month="2022-02")
    x = signal(w, 1, series)["flags"]
    assert x["H"] == x["P"] == 1 and x["T"] == 0


def test_official_dates_and_domain():
    url = "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901367.html"
    args = ("2022-02-16T09:30:00+08:00", "2026-12-15T08:50:00+08:00")
    assert clocks(date(2022, 1, 1), url, *args) == ["2022-02-16", "2023-02-03"]
    with pytest.raises(ValueError, match="URL"):
        clocks(date(2022, 1, 1), url.replace("gov.cn", "gov.cn.example"), *args)
    with pytest.raises(ValueError, match="clock"):
        clocks(date(2022, 2, 1), url, *args)


def test_required_columns_and_row_identity():
    rows = [
        ["", "环比涨跌幅（%）", "同比涨跌幅（%）"],
        ["居民消费价格", "0.1", "0.2"],
        ["服务", "0.3", "0.4"],
        ["租赁房房租", "-0.1", "-0.2"],
    ]
    assert values(rows) == [-1, -2, 3, 4]
    with pytest.raises(ValueError, match="duplicate"):
        values(rows + rows[-1:])
    rows[0][1:] = rows[0][:0:-1]
    with pytest.raises(ValueError, match="columns"):
        values(rows)
