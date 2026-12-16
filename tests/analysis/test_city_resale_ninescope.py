"""A common action cannot pick separate winners or change coverage."""

from scripts.analysis.city_resale_ninescope import month, summarize


def test_ties_do_not_trigger_and_same_tick_cannot_split_a_cell():
    cells = {
        k: {"forecast_pct": {"A": a}, "observed_pct": y}
        for k, a, y in (
            ("x", 2, -1),
            ("y", 1, 1),
            ("z", 3, -2),
            ("w", 2, 3),
            ("p", 0, -1),
            ("q", -1, -2),
        )
    }
    prices = {"x": 999, "y": 999, "z": 1000, "w": 1001}
    r = month(cells, cells, prices, -1)
    assert r["eligible"] == 4
    assert r["national"] == {"net": 0, "changed": 0, "delta": 0}
    assert r["local"] == {"net": 1, "changed": 1, "delta": -4.5}
    assert r["individual"]["net"] == 2
    assert summarize([r, r])["individual"]["drop"] == 2


def test_zero_target_in_positive_cell_has_cost_but_no_vote():
    cells = {
        k: {"forecast_pct": {"A": -2}, "observed_pct": y}
        for k, y in (("a", 1), ("b", 0))
    }
    r = month(cells, cells, {"a": 1001, "b": 1000}, 1)
    assert r["national"] == {"net": 1, "changed": 2, "delta": -4}
    assert r["local"] == {"net": 1, "changed": 1, "delta": -3}
    assert summarize([])["national"]["drop"] == 0
