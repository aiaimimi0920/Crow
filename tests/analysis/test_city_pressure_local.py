from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_pressure_local import project, transfer


@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize("wins", [8, 9, 11, 12, 15, 16])
def test_strict_wins_both_directions_and_no_bridging(side, wins):
    at = date(2021, 8, 12)
    ref, local = {}, {}
    for i in range(1, 7):
        j = date(2021, i, 1)
        ref[j] = at, {k: 100 if n < wins else 100 + side for n, k in enumerate(BASKET)}
        local[j] = at, {"北京": 100 + side}
    w = {
        "origin": str(at),
        "issued_on": str(at),
        "reference_month": "2021-06",
        "target_month": "2022-02",
        "cities": {
            "北京": {
                "eligible": True,
                "forecast_pct": {**dict.fromkeys("UFA", side), "Q": -side / 2},
            }
        },
    }

    def cell():
        return project(ref, local, w, w, "initial")["cities"]["北京"]

    c = cell()
    assert c["wins"] == wins
    for k, limit in zip("VHJ", (12, 9, 16), strict=True):
        assert c["forecast_sign"][k] == (side if wins >= limit else -side)
    local[date(2021, 7, 1)] = at, {"北京": 90}
    assert cell() == c
    ref[j] = date(2021, 8, 13), ref[j][1]
    assert cell()["wins"] is None
    assert cell()["forecast_sign"]["V"] == -side


def test_transfer_equal_months_exclusions_and_required_overlap():
    def row(origin, values):
        return {
            "origin": origin,
            "cities": {
                i: {"wins": rank, "observed_sign": y, "forecast_sign": {"A": 1}}
                for i, (rank, y) in enumerate(values)
            },
        }

    rows = [
        row("2021-01-12", [(15, 1), (10, -1)]),
        row("2022-01-12", [(12, 1), (11, -1), (None, 1)]),
        row("2022-02-12", [(13, -1), (12, -1), (1, 1)]),
        row("2022-03-12", [(12, 1)]),
    ]
    result = transfer(rows, None)
    assert result["months"] == 2 and result["mean_delta_pp"] == 0
    assert result["strong"] == {"n": 3, "hits": 1}
    assert transfer(rows, -1)["mean_delta_pp"] is None
