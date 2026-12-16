from dataclasses import replace

import pytest

from scripts.analysis.run_city_revision_learning import Example, call, fit, inputs


def records() -> list[Example]:
    return [
        Example(
            "wide", f"2019-{m:02}-12", "2020-07-17", 1, (1.0, 0.4), 1 if m <= 5 else -1
        )
        for m in range(1, 13)
    ]


def test_fit_rejects_own_panel_same_day_immature_and_flat() -> None:
    rows = records()
    day = "2020-08-15"
    a = fit(rows, "fresh", day, 1, "B")
    assert a["months"] == 12 and a["correct"] == 5 and a["beta"][0] < 0
    extras = [replace(rows[0], ready=x) for x in (day, "2020-09-10")]
    extras.extend(replace(rows[0], group=x) for x in ("fresh", "external", "primary"))
    extras.extend([replace(rows[0], truth=0), replace(rows[0], side=-1)])
    assert a == fit(rows + extras, "fresh", day, 1, "B")
    assert fit(rows + extras, "fresh", day, 1, "M")["rows"] == 13
    assert fit(rows, "wide", day, 1, "B")["rows"] == 0
    assert fit(rows[:-1], "fresh", day, 1, "B")["beta"] is None
    assert (
        fit([replace(r, truth=1) for r in rows], "fresh", day, 1, "B")["beta"] is None
    )


def test_month_weight_not_inflated_by_shared_reversal() -> None:
    rows = records()
    args = ("out", "2020-08-15", 1)
    dupes = rows + [rows[0]] * 10
    assert fit(dupes, *args, "B")["beta"] == pytest.approx(
        fit(rows, *args, "B")["beta"]
    )
    assert fit(dupes, *args, "W")["beta"][0] > 0
    c = {"forecast_pct": {"I": -2.0, "N": 1.0}, "ticks": [995, 1000, 1000, 1010]}
    assert inputs(c, (0, 13)) == pytest.approx((1, 0.5, 2 / 3, 0.5, 0.5, 0, 1))
    models = {j: fit(dupes, *args, j) for j in "BMAW"}
    r = call(c, (1.0, 0.4), models)
    assert (
        r["forecast_pct"]["B"] == -2
        and r["forecast_pct"]["W"] == 1
        and r["forecast_pct"]["H"] == 0.5
    )
    assert call(c, (), {})["forecast_pct"]["B"] == 1
