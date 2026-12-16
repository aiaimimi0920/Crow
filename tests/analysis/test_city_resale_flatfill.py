from datetime import date

import pytest

from scripts.analysis.city_resale_flatfill import (
    bounds,
    cohort,
    history,
    passes,
    predict,
    proposals,
    summary,
)


def test_half_tick_touch_disagreement_and_even_median():
    up = bounds([1001, 1001, 1001])
    down = bounds([999, 999, 999])
    data = {"a": up, "b": down, "c": up}
    assert cohort(data, data, "c") == [x + y for x, y in zip(up, down, strict=True)]
    sure = cohort(data, data, "b")
    assert proposals(sure, sure)["P"] == pytest.approx(0.3003001)
    assert proposals(sure, down)["P"] == 0
    weak = proposals(sure, [0, 1, 3])
    assert weak["C"] > 0 and weak["P"] == 0


def test_existing_direction_and_offsetting_months_untouched():
    days = [date(2020, m, 1) for m in range(1, 4)]
    cal = {d: (d, {"flat": t}) for d, t in zip(days, [999, 1001, 1000], strict=True)}
    out, evidence = predict({"a": 0.000001, "flat": 0}, cal, {}, days)
    assert not evidence
    assert set(out["a"].values()) == {0.000001}
    assert not any(out["flat"].values())
    w = {
        "issued_on": "2020-05-12",
        "origin": "2020-05-12",
        "reference_month": "2020-03",
    }
    assert history(cal, w, 2) == days
    cal[days[1]] = (date(2020, 5, 13), {})
    with pytest.raises(ValueError, match="clock"):
        history(cal, w, 2)


def test_do_not_count_overlapping_success_as_independent_or_a_flat_loss_as_neutral():
    def cell(m, y):
        f = {"L": 0, **proposals([1, 16000000, 17000000], [1, 16000000, 17000000])}
        return {
            "city": "a",
            "origin": f"2020-{m:02}-12",
            "forecast_pct": f,
            "forecast_sign": {k: (x > 0) - (x < 0) for k, x in f.items()},
            "observed_pct": y,
            "observed_sign": y,
            "evidence": {},
        }

    rows = [{"a": cell(i, 1)} for i in range(1, 7)]
    z = summary(rows)
    assert z["fills"]["P"]["spaced"]["n"] == 1
    assert z["fills"]["P"]["without_one"] == 0
    assert passes(z, False) and not passes(z, True)
    p = summary([*rows, {"a": cell(7, 0)}])["fills"]["P"]
    assert (p["gained"], p["lost"], p["wrong"], p["net"]) == (6, 1, 1, 5)
    assert p["without_one"] == -1 and p["spaced"]["n"] == 2
