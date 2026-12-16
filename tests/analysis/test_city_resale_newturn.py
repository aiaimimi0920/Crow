import pytest

from scripts.analysis.city_resale_newturn import decide, selection


def test_a_strong_recent_reversal_changes_the_shorter_comparison():
    d = decide(-1, [(2, 2), (1, 1), (-1, -1), (-2, -2)])
    assert d["B"] and d["P"] and not d["A"] and not d["C"] and not d["R"]
    assert not d["H"] and d["Y"]
    assert decide(1, [(-1, -1)] * 4)["H"]
    with pytest.raises(ValueError, match="history"):
        decide(-1, [(1, 1)] * 3)


def test_dual_support_requires_both_and_compounds():
    assert not decide(-1, [(1, -1)] * 4)["B"]
    assert not decide(-1, [(1, 1), (-1, -1), (0, 0), (1, 1)])["B"]
    assert decide(1, [(1, 1), (-1, -1), (0, 0), (1, 1)])["B"]


def test_equal_count_comparison_stratifies_by_direction():
    def row(y, side, selected):
        f = {"D": -side, "B": side if selected else -side, "Y": side}
        return {
            "forecast_pct": f,
            "forecast_sign": f,
            "observed_pct": y,
            "observed_sign": y,
        }

    t = "2020-02-12"
    result = selection(
        {
            (t, 1): [row(1, 1, True), row(-1, 1, False), row(-1, 1, False)],
            (t, -1): [row(-1, -1, True)],
        }
    )
    assert result == {
        "mixed": [[t, 1, 3, 1, 1, "-1/3"]],
        "actual": 2,
        "expected": "2/3",
    }
