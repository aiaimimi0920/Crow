import pytest

from scripts.analysis.city_stock_source import HEADER, extract, parse


def test_printed_precision_and_inventory_units():
    assert parse("2189/-7/4.0/18.3") == {
        "stock": 2189,
        "yoy": -7,
        "daily_tenths": 40,
        "months_tenths": 183,
    }
    assert parse("zero") is None
    with pytest.raises(ValueError, match="inconsistent"):
        parse("2189/-7/4.0/1.8")


def test_requires_inventory_header_and_vendor():
    pages = [""] * 3 + [
        "图表21：12个重点城市商品房库存及去化周期\n"
        + HEADER
        + "\n北京 2,189 -7% 4.0 18.3 0.1\n泉州 685 20% 0.0 594.4 -53.65\n来源：Wind，国金证券研究所"
    ]
    assert extract(pages) == (4, "wind", {"北京": "2189/-7/4.0/18.3", "泉州": "zero"})
    with pytest.raises(ValueError, match="vendor"):
        extract([p.replace("Wind", "other") for p in pages])
    with pytest.raises(ValueError, match="header"):
        extract([p.replace("万方", "套") for p in pages])
