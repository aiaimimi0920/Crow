from datetime import date

import pytest

from scripts.analysis.city_financing_source import (
    BASE,
    DATES,
    LAST,
    LPR,
    QUOTE_LINK,
    SHEET,
    directory,
    parse,
)
from src.analysis.six_month.contracts import add_months


def archive():
    def item(link, title, day):
        return f'<li><a href="{link}" title="{title}">{title}</a><span>[ {day} ]</span></li>'

    return item(QUOTE_LINK, LPR, LAST) + "".join(
        item(f"./201501/t20150101_{i}.html", SHEET + day, day)
        for i, day in enumerate(DATES)
    )


def test_directory_rejects_link_substitution_conflicting_dates_and_duplicates():
    text = archive()
    assert directory(text.encode())["boc"] == BASE + QUOTE_LINK[2:]
    for bad in (
        text * 2,
        text.replace("./", "https://example.org/", 1),
        text.replace(LAST, "2026-10-20"),
        text.replace(DATES[1], DATES[0]),
    ):
        with pytest.raises(ValueError):
            directory(bad.encode())


def table(rows):
    return (
        "<table>"
        + "".join("<tr><td>" + "</td><td>".join(row) + "</td></tr>" for row in rows)
        + "</table>"
    )


def test_historical_benchmark_is_not_a_shorter_loan():
    text = f"<h2>{SHEET}{DATES[0]}</h2>" + table(
        [
            ["项目", "年利率（%)"],
            ["二、中长期贷款", ""],
            ["三至五年（含五年）", "6.45"],
            ["五年以上", "6.60"],
        ]
    )
    assert parse(text.encode(), DATES[0]) == [(DATES[0], 660)]
    for bad in (
        text.replace("五年以上", "五年以内"),
        text.replace("6.60", "6.600"),
        text.replace(DATES[0], DATES[1]),
        text.replace("三至五年（含五年）", "五年以上"),
    ):
        with pytest.raises(ValueError):
            parse(bad.encode(), DATES[0])


def quotes():
    return f"<h2>{LPR}</h2><h2>全国银行间同业拆借中心发布的{LPR}</h2>" + table(
        [["LPR报价", "1年期", "5年期以上"]]
        + [
            [str(add_months(date.fromisoformat(LAST), -i)), "3.00%", "3.50%"]
            for i in range(88)
        ]
    )


def test_quote_calendar_uses_five_year_column():
    rows = parse(quotes().encode(), "boc")
    assert (
        len(rows) == 88 and rows[0] == ("2019-08-20", 350) and rows[-1] == (LAST, 350)
    )


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("2025-01-20", "2025-02-20"),
        ("2025-01-20", "2025-01-19"),
        ("5年期以上", "1年期"),
        ("3.50%", "3.50"),
        ("全国银行间同业拆借中心", "其他"),
    ],
)
def test_fail_on_different_period_unit_or_provider(a, b):
    with pytest.raises(ValueError):
        parse(quotes().replace(a, b, 1).encode(), "boc")
