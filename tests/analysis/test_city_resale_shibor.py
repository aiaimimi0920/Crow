"""The issue day's quote must not influence the call."""

from scripts.analysis.city_resale_shibor import actions, change, sources


def test_strict_cutoff_and_delay():
    prices = {f"{i:03d}": [i, 2 * i, 10] for i in range(90)}
    days = list(prices)
    assert change(days, prices, "079", 0) is None
    assert change(days, prices, "080", 0) == {
        "span": ["000", "019", "060", "079"],
        "twice": [120, 240, 0],
    }
    assert change(days, prices, "085", 5) == change(days, prices, "080", 0)
    assert change(days, prices, "084", 5) is None


def test_direction_and_ties():
    assert actions([4, 3, 2], 1, True) == "BC"
    assert actions([-2, -3, -5], -1, True) == "PBD"
    assert actions([5, 3, 5], 1, False) == "D"
    assert actions([5, 3, 5], -1, True) == ""


def test_dates():
    rows, stamp = sources()
    assert min(rows) == "2011-01-04" and max(rows) == "2026-04-30" < stamp[:10]
