import pytest

from scripts.analysis.run_city_saving_attribution import (
    Change,
    align,
    audit,
    selections,
)


def row(m: str, sign: int, net: int) -> Change:
    return Change(m, sign, -1, "up", net, 0.5)


def test_whole_report_controls_and_missing_saving() -> None:
    a, b, c = row("a", -1, 1), row("b", -1, 1), row("c", 1, -1)
    result = audit([a, a, b, c, row("d", 0, -1)])
    assert result["loan"]["net"] == 1 and result["loan_known"]["net"] == 2
    assert result["worst_drop_one"] == 1 and result["equal_report_hit"] == 1
    assert result["controls"]["all"]["total"] == 3
    assert result["controls"]["same_rows"]["total"] == 2
    assert result["supported"]
    assert not audit([a, b])["supported"]
    assert not audit([a, c])["supported"]
    assert not audit([a, b, row("d", 1, 1)])["supported"]
    assert not audit([])["supported"]


def test_shared_choice_must_preserve_both_sizes() -> None:
    a, b, c = row("a", -1, 1), row("b", 1, 1), row("c", 1, -1)
    result = selections([a, b, c], [a, a, b, c, c])
    assert result["rows"] == (1, 2)
    assert result["same_rows"]["total"] == 2
    assert result["same_rows"]["at_least"] == 1
    with pytest.raises(ValueError, match="conflicting"):
        selections([a], [row("a", 1, -1)])


def test_receipts_must_match() -> None:
    cell = {
        "observed_pct": 1,
        "observed_sign": 1,
        "forecast_pct": {"N": -2, "X": -2, "B": 1},
        "forecast_sign": {"N": -1},
        "raw": True,
        "left": True,
        "right": True,
    }
    a = {"origin": "2021-11", "cities": {"a": cell}}
    b = {
        "origin": "2021-11",
        "cities": {"a": {**cell, "flow": {"end": "2021-10", "saving": -1, "loan": -1}}},
    }
    assert align(a, b) == [Change("2021-10", -1, -1, "up", 1, -3)]
    with pytest.raises(ValueError, match="dates"):
        align(a, {**b, "origin": "2021-12"})
    cell["right"] = False
    with pytest.raises(ValueError, match="confirmed"):
        align(a, b)
