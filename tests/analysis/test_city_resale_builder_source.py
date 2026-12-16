import pytest

from scripts.analysis.run_city_resale_builder_source import (
    CN,
    prose,
    reconcile,
    table_values,
)


def test_only_the_known_conflict_is_quarantined():
    a = [[9207, 1], [20230, -85]]
    b = [[9207, 1], [23230, -85]]
    assert reconcile("2025-07", [a, a], b) is None
    with pytest.raises(ValueError, match="conflicting"):
        reconcile("2025-08", [a], b)
    with pytest.raises(ValueError, match="unexpected"):
        reconcile("2025-07", [b], b)


def test_funding_amounts_match_narrative_and_table():
    rows = [
        [CN[0], "2000", "0.5"],
        ["其中：国内贷款", "700", "-0.8"],
        ["自筹资金", "999", "1.2"],
    ]
    parsed = prose("其中，国内贷款700亿元，比上年下降0.8%；自筹资金999亿元，增长1.2%。")
    assert table_values(rows, False) == parsed == [[700, -8], [999, 12]]
    with pytest.raises(ValueError, match="subtotal"):
        table_values([[CN[1], "1600", "0.1"], *rows[1:]], False)
    with pytest.raises(ValueError, match="unexpected"):
        table_values([rows[0], rows[2], rows[1]], False)
    with pytest.raises(ValueError, match="conflicting"):
        prose(
            "国内贷款100亿元，增长1.2%；国内贷款101亿元，增长1.2%；自筹资金999亿元，增长1.2%"
        )
