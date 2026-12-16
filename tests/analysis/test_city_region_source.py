import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_region_source import EN, NEW, select


@pytest.mark.parametrize("en", [True, False])
def test_only_monthly_columns_of_declared_quartets(en):
    names = list(EN) if en else list(NEW)
    rows = [
        [a, "99.3", "105", "113", b, "101.2", "109", "113"]
        for a, b in zip(names[:4], names[4:], strict=True)
    ]
    rows.append(["other", "not an input"])
    city = select([(rows, 4)], en, False, False)
    assert tuple(city) == NEW and city[NEW[0]] == 99.3 and city[NEW[4]] == 101.2
    rows[0][1] = "--"
    with pytest.raises(ValueError, match="monthly"):
        select([(rows, 4)], en, False, True)


def test_no_trade_marker_requires_explicit_note_and_never_shifts_columns():
    rows = [[k, "101", "88", "102", "89", "103", "90"] for k in NEW]
    rows[0][3] = "--"
    with pytest.raises(ValueError, match="monthly"):
        select([(rows, 2)], False, True, False)
    result = select([(rows, 2)], False, True, True)
    assert [result[b][NEW[0]] for b in BANDS] == [101, None, 103]
    assert [result[b][NEW[1]] for b in BANDS] == [101, 102, 103]
    with pytest.raises(ValueError, match="duplicate"):
        select([(rows + [rows[1]], 2)], False, True, True)
    with pytest.raises(ValueError, match="missing"):
        select([(rows[:-1], 2)], False, True, True)
