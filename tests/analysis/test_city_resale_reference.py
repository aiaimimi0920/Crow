import pytest

from scripts.analysis.city_resale_reference import select


def test_only_predeclared_columns_and_never_averages():
    names = {"A": "甲", "B": "乙"}
    anchors = {"甲": 100.1, "乙": 99.9}
    rows = [
        ["A", "100.1", "110.2", "90", "other", "bad", "bad", "bad"],
        ["excluded", "", "", "", "B", "99.9", "98.1", "115"],
    ]
    assert select(rows, 4, names, anchors) == {"甲": [1001, 1102], "乙": [999, 981]}
    with pytest.raises(ValueError, match="wrong reference"):
        select(rows, 4, names, {**anchors, "甲": 100.2})
    with pytest.raises(ValueError, match="ambiguous"):
        select(rows + rows, 4, names, anchors)
    with pytest.raises(ValueError, match="missing"):
        select(rows[:1], 4, names, anchors)
