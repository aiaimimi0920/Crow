import pytest

from scripts.analysis.city_resale_banderosion import observations, predict, state
from scripts.analysis.run_city_resale_banderosion import exposure


def prices(v=998, y=1010):
    return [[(1000, 1050)] + [(v, y)] * 3, [(1000, 1020)] * 4]


def test_optional_fixed_base_does_not_change_total_control():
    months = ["2020-01", "2020-02", "2020-03", "2020-04"]
    source = {
        d: {"ticks": {k: {"甲": [[1000, 1000]] * 3} for k in ("resale", "new")}}
        for d in months
    }
    old, new = prices()
    pair = [
        {
            d: {"ticks": {"甲": [*row, None]}}
            for d, row in zip(months, old, strict=True)
        },
        {d: {"ticks": {"甲": row}} for d, row in zip(months, new, strict=True)},
    ]
    _, totals = observations(months, source, pair, "甲")
    assert state(totals) == (True, True, True, True)


def test_annual_base_effect_is_not_quarterly_evidence():
    p = prices(1002)
    assert state(p) == (True, True, False, False)
    f, eligible = predict(2, [p] * 3, p)
    assert eligible and f["Y"] == -1 and f["Q"] == f["P"] == 2
    assert state(prices(998, 1060)) == (True, False, True, True)


def test_ties_and_precision():
    p = prices(999)
    assert not state(p)[2] and state(p, 0)[2]
    p[0][0] = (1000, 1021)
    assert not state(p)[0] and state(p, 0)[0]
    with pytest.raises(ValueError):
        state([p[0][1:], p[1]])


def test_two_bands_do_not_pass_all_three():
    p = prices()
    assert predict(2, [p] * 3, p)[0]["P"] == -1
    f, _ = predict(2, [p, p, prices(1001)], p)
    assert f["P"] == 2 and f["M"] == f["T"] == -1
    for l, b in [(0, [p] * 3), (-1, [p] * 3), (2, None)]:
        assert set(predict(l, b, p)[0].values()) == {l}


def test_overlapping_reports_excluded_once():
    cell = {"forecast_sign": {"P": -1, "L": 1}, "observed_sign": -1}
    rows = [
        {"origin": t, "reports": list(v), "cities": {"甲": cell}}
        for t, v in [("2023-01-12", "abcd"), ("2023-04-12", "defg")]
    ]
    z = exposure(rows)
    assert z["without_release"] == 0 and z["by_release"]["d"] == 2
    assert len(z["gains"]["disjoint_origins"]) == 1
