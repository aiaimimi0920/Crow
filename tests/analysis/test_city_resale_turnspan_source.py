import pytest

from scripts.analysis.run_city_resale_turnspan_source import HEADER, table


def test_source_does_not_read_the_new_home_table_or_incomplete_rows():
    raw = f"""北京 25.0 0% 5% 2.0 1% 333 12%
二手房成交明细（万平方米）
{HEADER}
北京 37.8 11% -27% 116.7 -28% 1,400 8%
深圳 7.0 - -10% 12.0 -5% 312 4%
青岛 0.0 0% -99% 7.0 -4% 222 -5%
来源：ifind
成都 45.7 -2% 5% 200.0 3% 799 7%"""
    assert table(raw) == {"北京": [378, -27, 1400, 8]}
    with pytest.raises(ValueError, match="unrecognized"):
        table(raw.replace("二手房", "新房"))
    with pytest.raises(ValueError, match="duplicate"):
        table(raw.replace("深圳", "北京"))
