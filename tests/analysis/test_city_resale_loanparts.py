import pytest

from scripts.analysis import city_resale_loanparts as model
from scripts.analysis import run_city_resale_loanparts_source as source


def test_late_attachment_and_same_day_excluded():
    url = "https://qingdao.pbc.gov.cn/qingdao/126163/1234/2024062616264586975.pdf"
    assert source.latest("2024-06-24T14:26:36+08:00", url) == "2024-06-26"
    row = {"columns": [1], "public_by_day": "2026-02-12"}
    older = {"columns": [2] * 12, "public_by_day": "2026-01-21"}
    data = {"2026-01": row, "2025-12": older}
    assert model.visible(data, "2026-02-01", "2026-02-12") == ("2025-12", [2] * 12)
    assert model.visible(data, "2026-02-01", "2026-02-13") == ("2026-01", [1])
    assert model.visible(data, "2026-04-01", "2026-04-12") == (None, [])


def test_balance_and_format_guards():
    col = [110, 50, 40, 10, 60, 30, 29]
    assert source.validate([col], "2025-01") == [col]
    with pytest.raises(ValueError, match="split"):
        source.validate([[*col[:-1], 28]], "2025-01")
    with pytest.raises(ValueError, match="columns"):
        source.validate([col, col], "2025-01")
    with pytest.raises(ValueError, match="scope"):
        source.pdf_columns(source.TITLE + "单位：亿元", "2025-01")


def columns(c, b):
    return [[0, 0, 0, 0, x + y, x, y] for x, y in zip(c, b, strict=True)]


def test_operating_surge_is_not_consumer_signal():
    data = columns([100, 100, 100, 110], [100, 100, 100, 107])
    votes = model.decisions(data)
    assert votes["A"] and votes["P"] and votes["Y"] and not votes["B"]
    data[-1][-1] -= 1
    assert model.decisions(data)["B"]
    assert not model.decisions(columns([100, 100, 100, 101], [90] * 4))["A"]
    assert not model.decisions(columns([100, 100, 101, 103], [90] * 4))["C"]


def test_no_cross_year_fallback_and_no_upward_override():
    data = columns([100] * 6 + [115], [90] * 7)
    for d, cols in [(-2, data[-3:]), (2, data), (0, data)]:
        p = model.project_parts({"B": d, "N": 1}, cols)
        assert p["N"] == 1 and all(v == d for k, v in p.items() if k != "N")
    p = model.project_parts({"B": -2, "N": -3}, data)
    assert p["B"] == p["R"] == 1 and p["D"] == -2 and p["N"] == -3
    assert model.project_parts({"B": -2, "N": -3}, data[1:])["R"] == -2
