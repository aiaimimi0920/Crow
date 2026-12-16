import numpy as np
import pytest

from scripts.analysis.run_city_monthly_projection import (
    BASKET,
    FIRST,
    decide,
    features,
    fit,
    paths,
    project,
    ridge,
    spaced,
)
from src.analysis.six_month.contracts import add_months


def test_chronological_segments_and_recursive_window():
    s = np.arange(1, 13, dtype=float)[None, :]
    np.testing.assert_allclose(features(s), [[12, 10.5, 8, 3.5]])
    w = np.zeros((8, 4))
    w[:, 0] = 0.5
    p = paths(s, w)[0]
    np.testing.assert_allclose(p[0], [6] * 8)
    np.testing.assert_allclose(p[1], 12 * 0.5 ** np.arange(1, 9))
    np.testing.assert_equal(s[0], np.arange(1, 13))


def test_equal_month_ridge_and_zero_columns():
    x = np.zeros((12, 1, 4))
    x[:, :, 0] = 2
    y = np.ones((12, 1))
    for n in (1, 16):
        np.testing.assert_allclose(
            ridge(x.repeat(n, axis=1), y.repeat(n, axis=1)), [0.25, 0, 0, 0]
        )


def test_horizon_censoring_and_no_fit_on_latest_return():
    m = add_months(FIRST, 55)
    at = add_months(m, 2).replace(day=12)
    dates = [add_months(FIRST, j) for j in range(56)]
    ref = {
        j: (add_months(j, 1).replace(day=15), dict.fromkeys(BASKET, 100.1))
        for j in dates
    }
    assert fit(ref, dates[-2], 2, at) is None
    a = fit(ref, m, 2, at)
    assert a and a["counts"] == list(range(43, 35, -1))
    assert a["end"] == str(dates[-2])
    ref[m][1][BASKET[0]] = 101
    b = fit(ref, m, 2, at)
    assert b and b["context"] != a["context"]
    assert b["market"] == a["market"] and b["local"] == a["local"]
    ref[dates[22]] = (at, ref[dates[22]][1])
    with pytest.raises(ValueError, match="unavailable"):
        fit(ref, m, 2, at)


def test_two_path_confirmation_and_six_month_spacing():
    f = dict.fromkeys("UQTDZB", -2)
    a = np.ones((2, 6))
    c = decide(f, a)
    assert [c["forecast_pct"][k] for k in "BMNX"] == [1, 1, 1, -2]
    a[1, 5] = 0
    p = decide(f, a)["forecast_pct"]
    assert [p[k] for k in "BMNX"] == [-2, 1, -2, -2]
    assert decide(f, None)["forecast_pct"]["B"] == -2
    c.update(observed_pct=1, observed_sign=1)
    ws = [{"cities": {"one": c}} for _ in range(7)]
    assert spaced(ws)["n"] == 2
    assert spaced(ws[:-1])["n"] == 1


def test_bridge_predictions_advance_state_but_do_not_enter_six_month_path():
    m = add_months(FIRST, 11)
    cal = {
        add_months(m, j): (add_months(m, j + 1), {"sample": 100.1})
        for j in range(-11, 1)
    }
    w = {
        "reference_month": "2013-12",
        "issued_on": "2014-02-12",
        "cities": {"sample": {"forecast_pct": dict.fromkeys("UQTDZB", -2)}},
    }
    model = {
        "context": [0.0] * 12,
        "ready": "2014-01-01",
        "market": np.zeros((8, 4)),
        "local": [[a, 0, 0, 0] for a in [0.5, -1, 1, 1, 1, 1, 1, 1]],
    }
    row = project(cal, w, model)["sample"]
    assert row["forecast_pct"]["B"] == 1
    direct, recursive = row["projection"]
    assert len(direct) == len(recursive) == 6
    assert recursive[0] == pytest.approx(direct[0] / 8)
