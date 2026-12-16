import pytest

from scripts.analysis.city_resale_visitage import (
    orders,
    predict,
    replay,
    sources,
    timing,
)

APR = ("2017-04-12", "北京")
MAR = ("2017-03-12", "北京")
ROWS = [{"origin": t, "issued_on": t} for t, _ in (MAR, APR)]
EARLY = {
    "city": "北京",
    "kind": "M",
    "side": "1",
    "month": "2017-02",
    "published": "2017-03-07",
}
LATE = {**EARLY, "published": "2017-03-12"}
F = {"F": -2, "J": 1, "K": -3, "N": 0}


def test_first_eligible_issue_consumes_month_even_on_disagreement():
    calls = orders(ROWS, [LATE], [EARLY])
    assert calls[MAR]["B"] == calls[APR]["R"] == [EARLY]
    assert not calls[MAR]["G"] and not calls[APR]["A"] and not calls[APR]["O"]
    both = orders(ROWS, [LATE], [EARLY, {**EARLY, "side": "-1"}])
    assert not predict(F, both[MAR])[1]["B"]
    assert not both[APR]["A"]
    only = orders(ROWS, [LATE], [])[APR]
    assert only["A"] == [LATE] and not only["B"]


def test_new_and_lagged_reports_do_not_override_each_other():
    down = {**EARLY, "side": "-1", "month": "2017-03", "published": "2017-04-02"}
    calls = orders(ROWS, [EARLY], [down])
    assert set(calls) == {MAR, APR}
    assert calls[APR]["G"] == calls[APR]["B"] == [down]
    p, s = predict(F, calls[APR])
    assert s["R"] == 1 and s["B"] == -1
    assert p["R"] == p["Y"] == p["P"] == 1
    assert p["B"] == p["Z"] == -2 and p["M"] == -0.5 and p["T"] == -3
    assert predict(F, calls[MAR])[0]["T"] == 1.5
    assert not any(predict(dict.fromkeys(F, 0), calls[APR])[0].values())


def test_daily_and_mixed_never_enter_monthly():
    daily = {**EARLY, "kind": "D"}
    mixed = {**EARLY, "kind": "X", "side": "-1"}
    p, s = predict(F, orders(ROWS, [], [daily, mixed])[MAR])
    assert s["D"] == 1 and s["X"] == s["B"] == s["G"] == s["A"] == 0
    assert p["D"] == 1 and p["X"] == p["B"] == -2


def test_fixed_count_distribution_includes_ties_and_zero_forecasts():
    def row(x, y, b):
        return {"city": "北京", "forecast": {"F": x}, "signals": {"B": b}, "truth": y}

    data = [row(-2, 1, 1), row(1, -1, -1), row(0, 0, -1), row(-1, 1, 0)]
    assert timing(data)["北京"] == {
        "n": 3,
        "up": 1,
        "net": 2,
        "totals": 3,
        "at_least": 1,
        "distribution": {0: 1, 1: 1, 2: 1},
    }


def test_stop_on_issue_or_publication_mismatch():
    w = {
        **ROWS[0],
        "target_month": "2017-09",
        "reference_month": "2017-01",
        "cities": {"北京": {"forecast_pct": F}},
    }
    with pytest.raises(ValueError, match="mismatched"):
        replay([w], [{**w, "issued_on": "2017-03-13"}], {})
    with pytest.raises(ValueError, match="unpublished"):
        replay([w], [w], {MAR: {"B": [LATE]}})


def test_pinned_supplement_has_only_two_unseen_monthly_observations():
    old, new = sources()
    assert {r["month"] for r in new if r["kind"] == "M"} - {
        r["month"] for r in old
    } == {"2018-10", "2020-07"}
