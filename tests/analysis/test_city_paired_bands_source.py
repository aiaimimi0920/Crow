from types import SimpleNamespace

import pytest

from scripts.analysis.city_paired_bands_source import BANDS, PANEL, reconcile, select


def bulletin():
    rows = [["城市", *BANDS], ["环比", "同比"] * 3, ["上月=100", "上年同月=100"] * 3]
    rows += [[k, "100.1", "98", "100.2", "99", "100.3", "97"] for k in PANEL]
    rows += [["非样本"]] * 18
    title = "表3：2022年1月70个大中城市新建商品住宅销售价格分类指数"
    return SimpleNamespace(tables=[(title, rows)], text="")


def test_commercial_columns_require_month_units_and_whole_rows():
    page = bulletin()
    a = select(page, "2022-01")
    assert a["北京"] == [1001, 1002, 1003]
    with pytest.raises(ValueError, match="conflicting"):
        select(page, "2022-02")
    page.tables[0][1].pop()
    with pytest.raises(ValueError, match="truncated"):
        select(page, "2022-01")
    page = bulletin()
    page.tables[0][1][2][0] = "上年同月=100"
    with pytest.raises(ValueError, match="units"):
        select(page, "2022-01")


def test_no_trade_needs_footnote_and_reprint_disagreement_is_masked():
    page = bulletin()
    a = select(page, "2022-01")
    page.tables[0][1][3][1] = "—"
    with pytest.raises(ValueError, match="invalid monthly"):
        select(page, "2022-01")
    page.text = "表格中若含“—”，表示本月无成交记录"
    b = select(page, "2022-01")
    assert b[PANEL[0]][0] is None
    b[PANEL[0]][2] = 1002
    assert reconcile([a, b])[PANEL[0]] == [None, 1002, None]
