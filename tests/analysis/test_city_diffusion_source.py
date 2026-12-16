import pytest

from scripts.analysis.city_diffusion_source import CITIES_NEW, EN, panel, select
from scripts.analysis.city_transfer_tables import CITIES
from src.analysis.six_month.contracts import HOLDOUT_CITIES


def test_unused_cities_only_and_distinct_columns():
    assert set(CITIES_NEW).isdisjoint(CITIES + HOLDOUT_CITIES)
    rows = [[k, "101", "80", "97", "70", "102", "60"] for k in CITIES_NEW]
    rows.append(["未选", "bad"])
    result = select([(rows, 2)], False, True)
    assert [b["杭州"] for b in result.values()] == [101, 97, 102]
    assert all(set(b) == set(CITIES_NEW) for b in result.values())
    with pytest.raises(ValueError, match="ambiguous"):
        select([(rows + rows, 2)], False, True)


def test_documented_no_sale_never_becomes_a_flat_or_another_exception():
    rows = [[k, "101", "80", "97", "70", "102", "60"] for k in CITIES_NEW]
    rows[3][5] = "--"
    with pytest.raises(ValueError, match="missing monthly index"):
        select([(rows, 2)], False, True)
    result = select([(rows, 2)], False, True, documented_gap=True)
    assert result["144m2以上"]["合肥"] is None
    rows[2][5] = "--"
    with pytest.raises(ValueError, match="invalid monthly index"):
        select([(rows, 2)], False, True, documented_gap=True)


def test_english_market_halves_and_bad_evidence():
    names = list(EN)
    rows = [
        [a, "99.3", "bad", "bad", b, "101.7", "bad", "bad"]
        for a, b in zip(names[:4], names[4:], strict=True)
    ]
    result = select([(rows, 4)], True, False)
    assert result["南京"] == 99.3 and result["昆明"] == 101.7
    with pytest.raises(ValueError, match="missing"):
        select([(rows[:-1], 4)], True, False)
    rows[0][5] = "NaN"
    with pytest.raises(ValueError, match="index"):
        select([(rows, 4)], True, False)
    with pytest.raises(ValueError, match="nonconsecutive"):
        panel([], "retrieval")
