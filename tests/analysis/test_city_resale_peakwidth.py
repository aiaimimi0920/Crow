import pytest

from scripts.analysis.city_resale_peakwidth import audit, signal


def test_joint_confirmation_and_absent_slots():
    total = [1000, 1000, 1000]
    sizes = [[1001, 1002, 1003]] * 3
    assert signal(sizes, total, 2, 0) == ("SBDRLZ", 3)
    assert signal(sizes, total, 2, 1) == ("SBDRLP", 3)
    assert signal(sizes, total, 1, 1) == ("BR", 3)
    sizes[0] = [999, 1001, 1001]
    assert signal(sizes, total, 2, 0) == ("DRL", 2)
    sizes[1] = [None, 1001, 1001]
    assert signal(sizes, total, 2, 0) == ("D", None)
    with pytest.raises(ValueError, match="three sizes"):
        signal(sizes[:2], total, 2, 0)


def test_no_cross_month_or_cross_subset_matching():
    def cell(peak, sign, truth, slots):
        return {
            "width": ("", 1, 3, slots) if peak else None,
            "forecast_sign": {"K": sign},
            "observed_sign": truth,
            "observed_pct": truth,
        }

    def row(t, n, y):
        return {
            "origin": t,
            "cities": {
                "a": cell(True, -1, 1, n),
                "b": cell(True, -1, 1, n),
                "c": cell(False, 1 if n else -1, y, n),
            },
        }

    rows = [row("2020-01", 0, 1), row("2020-02", 1, 1), row("2020-03", 1, -1)]
    z = audit(rows, True)["ceiling"]
    assert z["pairs"] == 1 and z["up"] == 6
    assert z["up_no_slot"] == z["up_no_wrong"] == 2
    assert audit(rows, False)["ceiling"] is None
