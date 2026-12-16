import pytest

from scripts.analysis import run_city_resale_monthpair_source as src


def layout():
    words = [
        (0, 10, 8, 11, "2024年2月全国重点城市新房成交面积（单位：万平）"),
        (0, 65, 8, 66, "资料来源：万得"),
    ]
    for y, seq in [
        (25, src.HEAD),
        (35, ["一线", "北京", "5", "1%", "2%", "一线", "深圳", "6", "-2%", "1%"]),
    ]:
        words.extend((30 * i, y, 30 * i + 8, y + 2, v) for i, v in enumerate(seq))
    return words


def test_monthly_only():
    words = layout()
    assert src.table(words, {"北京", "深圳"})["rows"]["深圳"] == ["6", "-2%", "1%"]
    words[0] = (0, 10, 8, 11, "2024年全国重点城市新房成交面积（单位：万平）")
    assert src.table(words, {"北京", "深圳"}) is None


def test_ambiguous_column_not_used():
    words = layout()
    with pytest.raises(ValueError, match="ambiguous"):
        src.table(words + [words[-1]], {"北京", "深圳"})


def test_secondary_readback():
    row = ["7", "6%", "-3%"]
    ok, bad = src.confirm(
        {"甲": row, "乙": row, "丙": [None, "6%", "-3%"]}, "甲 7 6% -3% 乙 8 6% -3%"
    )
    assert ok == {"甲": row}
    assert bad == [["乙", "secondary"], ["丙", "incomplete"]]
