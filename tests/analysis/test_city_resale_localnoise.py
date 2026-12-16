from datetime import date
from math import isclose, tanh

import pytest

from scripts.analysis.city_resale_localnoise import (
    Fit,
    decide,
    features,
    instability,
    matched,
)
from src.analysis.six_month.contracts import add_months


def test_exact_history_excludes_current_quarter_and_guards_publication():
    m = date(2020, 1, 1)
    at = "2020-02-13"
    cal, ref = {}, {}
    for i in range(-38, 1):
        day = add_months(m, i)
        cal[day] = {"ticks": {"x": [999 if i % 2 else 1001]}, "public_by_day": at}
        ref[day] = {"ticks": {"y": [999], "z": [1000]}, "public_by_day": at}
    cal[add_months(m, -2)]["public_by_day"] = "2020-02-14"
    assert instability(cal, ref, m, at, ["x"]) == {"x": (2, 1)}
    assert not instability(cal, ref, add_months(m, -1), at, ["x"])
    with pytest.raises(ValueError, match="overlapping"):
        instability(cal, cal, m, at, ["x"])
    ref[add_months(m, -38)]["public_by_day"] = "2020-02-14"
    with pytest.raises(ValueError, match="unpublished"):
        instability(cal, ref, m, at, ["x"])


def test_signed_interactions_and_parent_control():
    c = {"forecast_pct": {"A": -1, "B": 0.5, "D": -1, "N": -1}, "ticks": (1005, 1000)}
    x = features(c, (0.5, -0.5), (1.5, 0.25))
    assert x[3:] == (-tanh(1), -0.5, 0.5, 1.5, 0.25, -1.5 * tanh(1), 0.125)
    f = Fit()
    for _ in range(35):
        f.update([(x, 1)])
    assert f.model() is None
    f.update([(x, 0)] * 12)
    out, scores = decide(c, f.model(), x)
    assert all(isclose(p, 35 / 36) for p in scores.values())
    assert out["B"] == out["R"] == 0.5 and out["L"] == out["T"] == -1
    assert decide(c, None, x)[0]["B"] == -1


def test_parent_matching_excludes_both_target_groups_and_weights_rows():
    def row(k, y):
        return ["2021-01-12", k, "2020-12", "2021-01-12", y, {"B": 0.1}]

    def group(rows):
        return {"all": {"audit": {"odds": {"records": rows}}}}

    ticks = {
        "a": [1001],
        "b": [1003],
        "c": [1002],
        "d": [1001],
        "e": [1002],
        "f": [999],
    }
    cal = {date(2020, 12, 1): {"ticks": ticks, "public_by_day": "2021-01-12"}}
    p = [row("a", 1), row("b", 0)]
    e = [row("c", 1), row("f", 1)]
    data = matched(
        {
            "primary": group(p),
            "external": group(e),
            "joint": group(p + e + [row("d", 1), row("e", 0)]),
        },
        cal,
    )
    assert data["primary"]["all"] == {"n": 2, "gap": 0.25}
    assert data["external"]["all"] == {"n": 1, "gap": 0.5}
    assert data["external"]["without_2021"]["gap"] is None
