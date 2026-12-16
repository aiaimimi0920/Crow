import pytest

from scripts.analysis.city_newhome_dual_source import (
    PANEL,
    Tables,
    extract,
    reconcile,
    tick,
)


def bulletin(yoy="101.2"):
    p = Tables()
    rows = [["城市", "环比", "同比"] * 2, ["上月=100", "上年同月=100"] * 2]
    for i in range(0, 52, 2):
        rows.append([PANEL[i], "99.9", yoy, PANEL[i + 1], "100", "98"])
    p.tables.append(("表1：2024年1月70个大中城市新建商品住宅销售价格指数", rows))
    return p


def test_dual_order_and_duplicates():
    p = bulletin()
    assert extract(p, "2024-01")[PANEL[0]] == [999, 1012]
    with pytest.raises(ValueError, match="precision"):
        tick("99.91")
    with pytest.raises(ValueError, match="month"):
        extract(p, "2024-02")
    p.tables[0][1][-1][0] = PANEL[0]
    with pytest.raises(ValueError, match="duplicate"):
        extract(p, "2024-01")


def test_no_selection_between_reprints():
    ref = {"observation_month": "2024-01", "market_pages": ["a", "b"]}
    with pytest.raises(ValueError, match="conflicting bulletins"):
        reconcile(ref, [bulletin(), bulletin("101.3")])
    p = bulletin()
    p.tables.extend(bulletin("101.1").tables)
    with pytest.raises(ValueError, match="conflicting tables"):
        extract(p, "2024-01")
