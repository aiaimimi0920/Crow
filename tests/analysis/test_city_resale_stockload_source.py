import pytest

from scripts.analysis.run_city_resale_stockload_source import CN, EN_AREA, area


def test_residential_sales_require_the_matching_parent_and_rate():
    child = ["其中：住宅", "13387", "-0.6"]
    total = [CN[0], "15133", "-3.6"]
    assert area([total, child], False, -6) == 13387
    assert (
        area([["商品房待售面积（万平方米）", "20000", "0.1"], child], False, -6) is None
    )
    with pytest.raises(ValueError, match="unmatched"):
        area([total, child], False, -5)
    with pytest.raises(ValueError, match="subtotal"):
        area([total, ["其中：住宅", "15134", "-0.6"]], False, -6)
    with pytest.raises(ValueError, match="conflicting"):
        area([total, child, total, child], False, -6)


def test_english_residential_subtotal_cannot_be_a_different_use():
    total = [EN_AREA, "1234", "1.2"]
    assert area([total, ["Ofwhich:ResidentialBuildings", "123", "0.0"]], True, 0) == 123
    with pytest.raises(ValueError, match="unmatched"):
        area([total, ["OfficeBuildings", "123", "0.0"]], True, 0)
