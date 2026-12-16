from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_driftbank import Bank, decide, signals
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("gap", [1, 2])
def test_direct_covariance_vs_innovation_update(gap):
    bank = Bank()
    y = np.array([0.5, -0.4, 0.1, 0.3, -1.2, 0.2, 0.3, 0.5])
    for x in y:
        bank.append(x)
    mean, var, fixed, vfixed = bank.forecast(gap)
    weights = []
    mus = []
    variances = []
    n = len(y)
    t = np.r_[np.arange(n), np.arange(n + gap, n + gap + 6)]
    for h in (1, 3, 6, 12):
        for r in (0.25, 1, 4):
            mat = 2.0 ** (-np.abs(t[:, None] - t) / h) + r * np.eye(len(t))
            hist = mat[:n, :n]
            pair = mat[:n, n:].sum(1)
            scale = 0.25 + 0.5 * y @ np.linalg.solve(hist, y)
            weights.append(np.linalg.det(hist) ** (-0.5) * scale ** (-2 - n / 2))
            mus.append(pair @ np.linalg.solve(hist, y))
            variances.append(
                (mat[n:, n:].sum() - pair @ np.linalg.solve(hist, pair))
                * scale
                / (1 + n / 2)
            )
    mu = np.average(mus, weights=weights)
    v = np.average(variances + np.square(mus), weights=weights) - mu**2
    np.testing.assert_allclose(
        [mean, var, fixed, vfixed], [mu, v, mus[7], variances[7]], rtol=1e-12
    )


def test_cutoffs_and_abstention():
    assert decide(1, [-1] * 5) == "D"
    assert decide(-1, [1.1] * 5) == "SDCMRF"
    assert decide(1, [2, -2, 1, -1.5, 0]) == "CR"
    assert decide(0, [5] * 5) == decide(1, None) == ""
    with pytest.raises(ValueError):
        Bank().forecast(2)


def data():
    days = [add_months(date(2013, 1, 1), i) for i in range(37)]
    cal = {
        d: {
            "ticks": {"甲": [1001], "乙": [999]},
            "public_by_day": str(add_months(d, 1)),
        }
        for d in days
    }
    rows = [
        {
            "reference_month": str(d)[:7],
            "issued_on": str(add_months(d, 2)),
            "origin": str(add_months(d, 2)),
            "cities": {"甲": {}, "乙": {}},
        }
        for d in days[34:36]
    ]
    return days, cal, rows


def test_preheat_and_no_future_dependence():
    days, cal, rows = data()
    z = signals(rows, cal)
    assert len(z) == 2
    assert all(idx[1] == "2015-12" for idx in z)
    cal[days[-1]]["ticks"]["甲"] = [1500]
    assert signals(rows, cal) == z
    cal[days[9]]["public_by_day"] = "2018-01-01"
    with pytest.raises(ValueError, match="unpublished"):
        signals(rows, cal)


def test_bridge_and_nonpositive_price_rejected():
    days, cal, rows = data()
    rows[-1]["origin"] = "2016-03-01"
    with pytest.raises(ValueError, match="misaligned"):
        signals(rows, cal)
    cal[days[0]]["ticks"]["乙"] = [0]
    with pytest.raises(ValueError, match="invalid price"):
        signals(rows, cal)
