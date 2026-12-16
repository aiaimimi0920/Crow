import pytest

from scripts.analysis.run_city_resale_buyersplit_source import HEADER, table


def test_new_home_table_and_paired_only():
    rows = [
        "新房成交明细（万平方米）" + HEADER,
        "北京 26.5 9% 0% 48.6 13% 1,222 36%",
        "深圳 13.3 -4% -23% 23.2 -22% 535 13%",
        "杭州 - - - - - - -",
        "南京 0.0 0% -100% 1.0 2% 12 30%",
        "来源：Wind，国金证券研究所",
    ]
    keys = {"北京", "杭州", "南京"}
    assert table(rows, "wind", keys) == {"北京": [265, 0]}
    with pytest.raises(ValueError, match="vendor"):
        table(rows, "ifind", keys)
    with pytest.raises(ValueError, match="duplicate"):
        table([*rows[:2], *rows[1:]], "wind", keys)
    with pytest.raises(ValueError, match="header"):
        table([rows[0].replace("万平方米", "套"), *rows[1:]], "wind", keys)
    with pytest.raises(ValueError, match="unrecognized"):
        table(rows + rows, "wind", keys)
