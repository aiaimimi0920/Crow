import pytest

from scripts.analysis.city_resale_landpoly import matches
from scripts.analysis.city_resale_landpoly_source import profile, prose, table


def test_project_use_and_location():
    a = prose(
        "北京公司通过挂牌方式联合取得武汉市宜昌路（见图1）土地用途均为商住用地。公司通过合作方式取得温州市项目（见图2）土地用途为住宅。"
    )
    b = table(
        "新增加房地产项目2个权益比例1北京市项目挂牌商业123100%2宜昌市项目拍卖住宅（社会租赁）123100%"
    )
    r = profile(a + b, ["北京", "温州", "宜昌", "武汉"])
    assert r["cities"] == {"北京": 1, "温州": 1, "宜昌": 1, "武汉": 1}
    assert r["open"] == {"武汉": 1, "宜昌": 1}
    with pytest.raises(ValueError, match="count"):
        table("新增加房地产项目2个权益比例1宜昌市项目拍卖住宅123100%")
    with pytest.raises(ValueError, match="incomplete"):
        prose("取得北京市项目（见图1）")


def test_matched_opposite_sides_and_empty_peers():
    result = matches(
        {
            ("t", 1, 1): ([-1], [1, -1]),
            ("t", 1, -1): ([1, 1], [-1]),
            ("v", 1, -1): ([-1], []),
        }
    )
    assert result["matched"] == 3
    assert result["edge"] == 5
    assert result["up_gap"] == -1.5
