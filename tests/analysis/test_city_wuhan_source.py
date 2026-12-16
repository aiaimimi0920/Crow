from datetime import datetime

import pytest

from scripts.analysis.city_wuhan_source import (
    BASE,
    BEIJING,
    DISTRICTS,
    NOTE,
    extract,
    listing,
    read,
    reconcile,
)

TITLE = "2024年3月新建商品房成交统计情况"
DAY = "2024-04-03"
AT = datetime(2026, 12, 12, tzinfo=BEIJING)
PATH = "202404/t20240403_1234567.shtml"


def table():
    rows = [
        ["区域", "商品住房", "写字楼", "商业", "其他", "合计"],
        ["成交套数", "成交面积"] * 5,
    ]
    for k in DISTRICTS:
        rows.append([k, "2", "95.09", "1", "3.1", "0", "0", "4", "12", "7", "110.19"])
    rows.extend(
        [
            [
                "合计",
                "30",
                "1426.35",
                "15",
                "46.5",
                "0",
                "0",
                "60",
                "180",
                "105",
                "1652.85",
            ],
            ["面积单位：平方米"],
            [NOTE],
        ]
    )
    return rows


def page():
    data = "".join("<tr><td>" + "</td><td>".join(r) + "</td></tr>" for r in table())
    return (
        f'<meta name="ArticleTitle" content="{TITLE}">'
        f'<meta name="PubDate" content="{DAY} 10:30">'
        f'<h2>{TITLE}</h2><div class="option"><span>{DAY} 10:30</span>'
        f"<span>武汉市住房和城市更新局</span></div><table>{data}</table>"
    )


def test_directory_locks_government_host_month_and_path():
    row = (
        f'<li><a href="{BASE}{PATH}" title="{TITLE}">{TITLE}</a><span>{DAY}</span></li>'
    )
    assert listing(row.encode()) == {"2024-03": (PATH, DAY)}
    for alt in (
        row + row,
        row.replace(BASE, "https://example.org/"),
        row.replace(PATH, "../other"),
        row.replace("202404/t", "202405/t"),
        row.replace(">2024年", ">2025年"),
    ):
        with pytest.raises(ValueError, match="ambiguous"):
            listing(alt.encode())
    with pytest.raises(ValueError, match="path"):
        read("../data", None)


def test_distinguish_commodity_housing_from_all_property_and_date_of_retrieval():
    result = extract(page().encode(), "2024-03", DAY, AT)
    assert result["units"] == 30 and result["area_hundredths_m2"] == 142635
    assert result["districts"] == 15 and result["usable"]
    assert result["published_at"] == "2024-04-03T10:30:00+08:00"
    assert result["input_available_at"] == AT.isoformat()


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("商品住房", "商品房"),
        ("平方米", "万平方米"),
        ("备案注销", "其他范围"),
        ("95.09", "95.091"),
        ("成交套数", "网签套数"),
        ("江汉区", "江岸区"),
        ("10:30", "10:31"),
        ("武汉市住房和城市更新局", "第三方"),
        ("2024年3月", "2024年4月"),
    ],
)
def test_reject_wrong_unit_or_clock_or_scope(a, b):
    with pytest.raises(ValueError):
        extract(page().replace(a, b, 1).encode(), "2024-03", DAY, AT)


def test_disputed_totals_are_quarantined_not_repaired():
    for column in (1, 5, 9):
        rows = table()
        rows[2][column] = "10"
        result = reconcile(rows, "2023-06")
        assert not result["usable"] and result["units"] == 30
        assert result["district_minus_total"][column - 1]
        assert result["components_minus_row_total"]["江岸区"]
        with pytest.raises(ValueError, match="arithmetic"):
            reconcile(rows, "2024-03")
    with pytest.raises(ValueError, match="arithmetic"):
        reconcile(table(), "2023-09")
    with pytest.raises(ValueError, match="scope"):
        reconcile(table(), "2025-05")


def test_article_time_needs_matching_listing_and_cannot_precede_month_close():
    with pytest.raises(ValueError, match="calendar"):
        extract(page().encode(), "2024-03", "2024-04-04", AT)
    with pytest.raises(ValueError, match="calendar"):
        extract(
            page().encode(),
            "2024-03",
            DAY,
            datetime(2024, 4, 3, 10, 29, tzinfo=BEIJING),
        )
    with pytest.raises(ValueError, match="calendar"):
        extract(page().replace(DAY, "2024-03-31").encode(), "2024-03", "2024-03-31", AT)
