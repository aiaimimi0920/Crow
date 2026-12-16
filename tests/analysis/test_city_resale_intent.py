import pytest

from scripts.analysis import city_resale_intent as m
from scripts.analysis.city_resale_intent_source import day, share


def test_clock():
    assert day("D:20240131233000+00'00'") == "2024-02-01"
    assert day("D:20231231121212") == "2024-01-01"
    assert day("") is None
    assert m.previous("2024-01-12") == "2023Q4"
    a = {"visible": "2024-03-22", "intent": 143, "net": -100, "type": "spending"}
    b = {"visible": "2022-12-27", "intent": 161, "net": -20, "type": "spending"}
    rows = {"2023Q4": a, "2022Q4": b}
    assert m.change(rows, "2024-03-12", "2024-03-22") is None
    assert m.change(rows, "2024-03-12", "2024-03-23") == [
        "2023Q4",
        "spending",
        -18,
        -80,
    ]
    assert m.change(rows, "2024-04-12", "2024-04-13") is None
    b["type"] = "direct"
    assert m.change(rows, "2024-03-12", "2024-03-23") is None
    assert m.change({}, "2025-01-12", "2025-01-12") is None


def test_survey_boundary():
    direct = "未来3个月内准备出手购买住房的居民占比为20.1%"
    spend = "未来三个月准备增加支出的项目：购房（20.1%）。"
    assert share(direct + spend, "2016Q4") == 201
    assert share("未来三个月准备增加支出的项目时，前五位为教育。", "2025Q1") is None
    with pytest.raises(ValueError):
        share(direct + spend.replace("20.1", "20"), "2016Q4")
    with pytest.raises(ValueError):
        share(spend + spend, "2019Q3")
    with pytest.raises(ValueError):
        m.table([{"quarter": "2022Q1"}], [{"quarter": "2022Q2"}])


@pytest.mark.parametrize("s", [-1, 1])
def test_joint_veto(s):
    info = ["2023Q2", "spending", -s, -s]
    assert m.actions(s, -s, info)["B"]
    assert not m.actions(s, 0, info)["B"]
    assert m.actions(s, s, info)["M"]
    info[-1] = s
    flags = m.actions(s, -s, info)
    assert flags["X"] and flags["I"] and not flags["B"]
    info[-1] = 0
    assert not m.actions(s, -s, info)["X"]
    assert not m.actions(s, -s, None)
    assert not m.actions(0, s, info)
