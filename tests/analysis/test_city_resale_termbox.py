from scripts.analysis.city_resale_termbox import (
    box,
    enumerate_tables,
    overlay,
    partition,
)


def test_strict_at_each_bound():
    assert box({"state": "scope_break"}) is None
    assert box({"state": "paired", "long": [5, 1], "short": [-7, 1]}) == "-+0"
    assert box({"state": "paired", "long": [5, 1], "short": [-8, 1]}) == "-+-"
    assert box({"state": "paired", "long": [1, 1], "short": [-2, 1]}) == "-00"


def test_action_vs_controls():
    assert overlay(4, "-+-") == {"P": -2, "D": -2, "S": -2, "T": -2, "B": 4, "H": 2}
    assert overlay(4, "-+0")["P"] == 4
    assert set(overlay(-2, None).values()) == {-2}


def test_shared_month_is_one_action():
    def row(y):
        return {
            "terms": {"month": "2019-02"},
            "cities": {
                "a": {
                    "cell": "-+-",
                    "observed_pct": y,
                    "observed_sign": y,
                    "forecast_pct": {"L": 2},
                }
            },
        }

    cells, upper = partition([row(1), row(-1)])
    # Errors for +1 and -1 move from (1, 3) to (2, 0).
    assert cells == {"-+-": [2, 0, -2]}
    assert upper == 0


def test_direction_alone_is_not_success():
    def group():
        return {
            "all": {"cells": {"-+-": [1, 1, -1], "+++": [3, 1, 2]}},
            "recent": {"cells": {"-+-": [1, -1, 1]}},
        }

    g = {"results": {k: group() for k in ("primary", "other48", "market16")}}
    z = enumerate_tables({"initial": g, "revision": g})
    assert (z["tables"], z["hits"], z["full"], z["recent"]) == (4, 3, 1, 0)
