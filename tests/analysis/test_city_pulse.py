from datetime import date

import pytest

from scripts.analysis.run_city_pulse import decide, inspect, speed


def test_speed_uses_previous_three_and_checks_clock():
    cal = {
        date(2024, m, 1): (date(2024, m + 1, 15), {"x": v})
        for m, v in enumerate([99.9, 100.2, 100.1, 100.0], 1)
    }
    month = date(2024, 4, 1)
    assert speed(cal, ("x",), month, date(2024, 5, 15)) == {"x": -1}
    with pytest.raises(ValueError, match="late"):
        speed(cal, ("x",), month, date(2024, 5, 14))
    cal[month][1]["x"] = 100.1
    assert speed(cal, ("x",), month, date(2024, 5, 16)) == {"x": 0}
    assert speed(cal, ("x",), date(2024, 3, 1), date(2024, 4, 15)) == {}


def call(q=1, local=-1, market=1, count=11, votes=(-1, -1, 0)):
    cell = {"forecast_pct": dict.fromkeys("UFAQ", q), "local": {"change": q}}
    return decide(
        cell,
        {"change": market},
        local,
        [-q] * count + [0] * (16 - count),
        dict(zip("SWC", votes, strict=True)),
    )


@pytest.mark.parametrize("q", [-1, 1])
def test_three_votes_and_coverage(q):
    assert call(q, -q, q, 11, (-q, -q, 0))["forecast_pct"]["B"] == -q / 2
    assert call(q, -q, q, 10, (-q, -q, 0))["forecast_pct"]["B"] == q
    assert call(q, -q, q, 11, (-q, 0, 0))["forecast_pct"]["B"] == q
    assert call(q, -q, -q, 11, (-q, -q, 0))["forecast_pct"]["B"] == q
    assert not call(0, 0, 0, 16, (0, 0, 0))["eligible"]
    with pytest.raises(ValueError, match="missing speed"):
        call(q, None, q)


def test_diagnostics_keep_prior_across_period_boundary_and_pair_same_side():
    def row(day, truth):
        a, b = call(), call(local=0)
        return {
            "origin": day,
            "cities": {
                "a": {**a, "observed_sign": truth, "observed_pct": truth},
                "b": {**b, "observed_sign": 1, "observed_pct": 1},
            },
        }

    rows = [row("2020-06-12", 1), row("2020-07-12", -1)]
    r = inspect(rows, "2020-07-12")
    assert r["groups"]["down"]["eligible_misses"] == r["groups"]["down"]["gained"] == 1
    assert r["origins"] == r["strata"] == 1 and r["error_gap_pp"] == 100
    rows[1]["cities"].pop("b")
    assert inspect(rows, "2020-07-12")["error_gap_pp"] is None
