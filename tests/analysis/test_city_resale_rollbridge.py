import pytest

from scripts.analysis.city_resale_rollbridge import bridges, totals


def test_boundary_pressure_and_equal_product():
    flat = [1000] * 4
    assert bridges(1, -0.95, flat, False) == "PBCD"
    assert bridges(1, -0.95, flat, True) == "B"
    assert bridges(25, -20, flat, False) == ""
    assert bridges(-20, 25, flat, False) == ""
    assert bridges(25, -20, [1000, 1002, 1000, 1001], True) == "C"
    assert bridges(-20, 25, [1000, 1000, 1000, 998], True) == "D"


def test_no_nonturn_or_invalid_factor():
    for a, b in ((1, 2), (-2, 0), (-100, 1)):
        with pytest.raises(ValueError, match="opposite"):
            bridges(a, b, [1000] * 4, False)


@pytest.mark.parametrize("stress", [True, False])
def test_missing_cell_preserves_all_calls(stress):
    assert bridges(2, -1, [None, 1000, 1000, 1000], stress) == ""


def test_flat_settlement_not_marked_as_directional_error():
    q = totals(
        [
            {
                "net": 0,
                "correct": [1, 0],
                "adverse": -1,
                "changed": False,
                "delta": 1,
                "half": 2,
                "ticks": [None, 1000, 1000, 1000],
            }
        ]
    )
    assert q["wrong"] == q["changes"] == 0 and q["pairs"] == {"1,0": 1}
    assert q["missing"] == 1
