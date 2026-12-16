"""Reject table drift and verify column placement using a synthetic row."""

import pytest

from scripts.analysis.run_city_resale_monthtail_source import HEADER, extract

TEXT = (
    "二手房成交明细（万平方米） "
    + HEADER
    + "\n北京 1.2 -1% 10% 12.3 -18% 1,206 -2%\n来源：wind"
)
EXPECTED = {"北京": [12, 10, 1206, -2]}


def test_mtd_not_week_or_year():
    assert extract(TEXT, "wind", EXPECTED, {"北京": -1}) == {"北京": [123, -18]}


@pytest.mark.parametrize(
    "old,new",
    [
        ("万平方米", "套"),
        ("wind", "ifind"),
        ("-1%", "1%"),
        ("10%", "11%"),
        ("-18%", "-101%"),
    ],
)
def test_bad_mtd(old, new):
    with pytest.raises(ValueError):
        extract(TEXT.replace(old, new), "wind", EXPECTED, {"北京": -1})
