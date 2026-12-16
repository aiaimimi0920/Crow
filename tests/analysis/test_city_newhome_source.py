import pytest

from scripts.analysis.city_newhome_source import HEADER, extract, parse


def test_table_boundaries_and_partial_rows():
    pages = [""] * 3 + [
        "图表 14：35 城新房成交明细（万平方米）\n"
        + HEADER
        + "\n武汉 8.6 7% 21% 9.2 -1% 1,200 -10%",
        "温州 3.9 -4% 1.3 244 -3%\n北京 0.0 0% 5% 2.2 0% 12 0%\n图表18：15 城二手房成交明细\n武汉 5.2 0% 1% 1.0 4% 121 3%",
    ]
    assert extract(pages) == (
        4,
        {"武汉": "8.6/21/-1/-10", "温州": "missing", "北京": "zero"},
    )
    with pytest.raises(ValueError, match="boundary"):
        extract(pages[:-1])
    with pytest.raises(ValueError, match="duplicate"):
        extract(pages[:4] + [pages[3]] + pages[4:])


def test_missing_is_not_zero_growth():
    assert (
        parse("missing") is None and parse("absent") is None and parse("zero") is None
    )
    assert parse("1.2/0/0/-100") == {"area": 1.2, "week": 0, "month": 0, "year": -100}
    for text in ("0.0/0/0/0", "1.2/-101/0/0", "1.2/0/0"):
        with pytest.raises(ValueError, match="invalid"):
            parse(text)
