from datetime import date

import pytest

from scripts.analysis.run_city_resale_areaflow_source import (
    COLUMNS,
    REGIONS,
    amounts,
    integer,
    metadata,
    period,
)

TITLE = "2018年一季度地区社会融资规模增量统计表"
URL = "https://www.pbc.gov.cn/diaochatongjisi/116219/116225/123456/index.html"


def page(link):
    return f'<meta name="ArticleTitle" content="{TITLE}"><meta name="PubDate" content="2018-05-02"><h2>{TITLE}</h2><p>2018-05-02 12:45:00</p><a href="{link}">表</a>'.encode()


def test_link_may_be_newer_than_page():
    d, u, link = metadata(page("2018080611010524070.xls"), TITLE, URL)
    assert d == date(2018, 5, 2) and link == date(2018, 8, 6)
    assert u.endswith("/123456/2018080611010524070.xls")


def test_only_official_workbooks_with_aligned_title():
    for href in ("https://example.org/doc.xls", "table.xlsx?x=3", "/other/book.xls"):
        with pytest.raises(ValueError):
            metadata(page(href), TITLE, URL)
    with pytest.raises(ValueError):
        metadata(page("report.xls"), TITLE.replace("一季度", "上半年"), URL)


def test_periods_and_signed_half_grid():
    assert period("2014年1季度地区社会融资规模统计数据") == "2014-03"
    assert period("2019年地区社会融资规模增量统计表") == "2019-12"
    assert [integer(x) for x in (-1.5, 0, 1.5)] == [-2, 0, 2]
    for v in ("1", True, float("nan")):
        with pytest.raises(ValueError):
            integer(v)


def test_validate_region_and_column_shift():
    rows: list[list] = [[] for _ in range(9)]
    rows[1] = [TITLE]
    rows[3] = ["单位：亿元人民币"]
    rows[6] = ["", "", "", COLUMNS[0], "", *COLUMNS[1:]]
    rows += [["", r, 999, 1, 100, -2, 3, -4] for r in [*REGIONS, "上海", "西藏"]]
    data = amounts(rows, "2018-03")
    assert set(data) == set(REGIONS) and data["湖北"] == [1, -2, 3, -4]
    with pytest.raises(ValueError):
        amounts(rows, "2018-06")
    rows[10] = rows[9]
    with pytest.raises(ValueError):
        amounts(rows, "2018-03")
