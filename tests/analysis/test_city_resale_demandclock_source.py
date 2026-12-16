import pytest

from scripts.analysis import run_city_resale_demandclock_source as src


def layout():
    words = [
        (0, 10, 8, 11, "2024年2月全国重点城市新房库存面积及去化周期（单位：万平、月）"),
        (0, 65, 8, 66, "资料来源：万得"),
    ]
    for y, seq in [
        (25, src.HEAD),
        (35, ["一线", "北京", "2047", "0.02%", "-12%", "26.6", "-3%", "47%"]),
    ]:
        words.extend((30 * i, y, 30 * i + 8, y + 2, v) for i, v in enumerate(seq))
    return words


def test_separate_inventory_and_months():
    t = src.table(layout(), {"北京"})
    assert t["rows"]["北京"] == ["2047", "0.02%", "-12%", "26.6", "-3%", "47%"]
    assert src.confirm(t["rows"], "北京 2047 0.02% -12% 26.6 -3% 47%")[1] == []
    assert src.confirm(t["rows"], "北京 2047 0.02% -12% 26.6 -3% 4%")[0] == {}


def test_missing_rate_not_shifted():
    words = layout()
    del words[-3]
    assert src.table(words, {"北京"})["rows"]["北京"][3] is None
    with pytest.raises(ValueError, match="ambiguous"):
        src.table(words + words[-1:], {"北京"})


def test_prior_month_exception_is_specific_to_document():
    assert src.repeated("AP202402201622410156", "2024-01", "2023-12")
    assert not src.repeated("AP202402201622410156", "2024-01", "2023-11")
    assert not src.repeated("AP202401251618102262", "2024-01", "2023-12")
