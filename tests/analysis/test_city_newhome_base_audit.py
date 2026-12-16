import pytest

from scripts.analysis.city_newhome_base_audit import PANEL, monthly, read_tables


def test_ignore_noncommercial_table_and_misaligned_headers():
    with pytest.raises(ValueError, match="commercial index missing"):
        read_tables("<table><tr><td>新建住宅价格指数</td></tr></table>")
    header = "<tr><td>城市</td><td>新建商品住宅价格指数</td><td>城市</td><td>新建商品住宅价格指数</td></tr>"
    with pytest.raises(ValueError, match="not a monthly"):
        read_tables("<table>" + header + "<tr><td>同比</td></tr></table>")


def test_starred_beijing_and_only_monthly_column():
    names = [k if k != "北京" else "北京*" for k in PANEL] + ["其他"] * 18
    rows = [
        [a, "100.1", "105.0", "110.0", b, "100.1", "105.0", "110.0"]
        for a, b in zip(names[:35], names[35:], strict=True)
    ]
    assert monthly(rows) == {k: [1001] for k in PANEL}
    rows[-1][4] = "北京*"
    with pytest.raises(ValueError, match="duplicate"):
        monthly(rows)
    with pytest.raises(ValueError, match="shape"):
        monthly(rows[:-1])
