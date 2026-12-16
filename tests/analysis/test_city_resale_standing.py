from datetime import date

import pytest

from scripts.analysis.city_resale_standing import audit, decide, movement, tape


def test_rank_ties_and_majority():
    up = ({"k": 2, "q": 2}, {"k": 1, "q": 0})
    flat = ({"k": 1, "q": 2}, {"k": 3, "q": 4})
    assert movement([up, flat, up], "k", ["q"], -1) == -1
    assert movement([up, flat, flat], "k", ["q"], 1) == 0
    assert movement(None, "k", ["q"], 1) is None


def test_missing_does_not_veto_and_no_expansion():
    assert decide(1, True, None, None, None)["B"] == -0.5
    assert decide(-2, True, 1, -1, 0)["B"] == -2
    assert decide(2, False, -1, 0, 1)["B"] == 2
    assert decide(2, True, 0, 1, 1)["A"] == 2


def test_two_adjacent_windows_and_public_day():
    b = {
        date(2020, i, 1): {"public_by_day": "2020-08-15", "ticks": {"k": [1000 + i]}}
        for i in range(1, 8)
    }
    info = {"issued_on": "2020-08-15", "reference_month": "2020-07"}
    p = tape(b, ["k"], info)
    assert p[0] == ({"k": 1006}, {"k": 1007})
    assert p[-1][0]["k"] * 1007 == p[-1][1]["k"] * 1001
    b[min(b)]["public_by_day"] = "2020-08-16"
    with pytest.raises(ValueError, match="unpublished"):
        tape(b, ["k"], info)


def test_random_within_month_direction_only():
    def cell(s, y, tag):
        return {
            "bucket": tag,
            "forecast_sign": {"N": s, "D": -s},
            "forecast_pct": {"N": s, "D": -s / 2},
            "observed_sign": y,
            "observed_pct": y,
        }

    g = audit(
        [
            {
                "origin": "2019-01",
                "cities": {
                    "a": cell(1, 1, "support"),
                    "b": cell(1, -1, "mixed"),
                    "c": cell(-1, -1, "mixed"),
                },
            }
        ]
    )
    assert g["random_over_D"] == 0 and g["buckets"]["support"]["net"] == -1
