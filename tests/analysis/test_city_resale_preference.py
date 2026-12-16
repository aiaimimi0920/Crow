import pytest

from scripts.analysis.city_resale_preference import delta, rules
from scripts.analysis.city_resale_preference_source import parse


def test_order_and_precision():
    raw = "倾向于“更多投资”的居民占32.0%，倾向于“更多消费”的居民占26.4%，倾向于“更多储蓄”的居民占41.7%"
    assert parse(raw) == {"saving": 417, "consumption": 264, "investment": 320}
    for bad in [raw + raw, raw.replace("消费", "储蓄"), raw.replace("41.7", "41.8")]:
        with pytest.raises(ValueError):
            parse(bad)


def test_late_reports_and_absent_housing():
    a = {
        "visible": "2025-07-25",
        "net": -20,
        "intent": None,
        "saving": 620,
        "investment": 150,
        "consumption": 230,
    }
    b = {**a, "visible": "2024-08-09", "net": -40, "saving": 630, "investment": 140}
    surveys = {"2025Q2": a, "2024Q2": b}
    assert delta(surveys, "2025-07-12", "2025-07-25") is None
    z = delta(surveys, "2025-08-12", "2025-08-12")
    assert z == ["2025Q2", -10, 10, 0, 20, -20]
    assert rules(z, True)["B"] and not rules(z, True)["P"]
    assert not rules(z, False)["B"] and rules(z, False)["A"]
    assert delta(surveys, "2025-10-12", "2025-10-12") is None
    b["visible"] = "2025-09-01"
    assert delta(surveys, "2025-08-12", "2025-08-12") is None


@pytest.mark.parametrize("s,i,n", [(-1, 4, 3), (-4, 1, 3), (-4, 3, 2)])
def test_rounding_edges(s, i, n):
    assert not rules(["2024Q1", s, i, 2, n, 4], True)["B"]
