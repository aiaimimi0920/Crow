import pytest

from scripts.analysis.run_city_monthly_projection import BASKET, FIRST, fit
from scripts.analysis.run_city_projection_surprise import decide, evidence, ranking
from src.analysis.six_month.contracts import add_months


def test_fractional_alert_budget_and_pairs():
    h, n, z = ranking([1, 1, 1, 2, 2, 2], [True, False, False, True, False, True])
    assert h == pytest.approx(2 + 2 / 3)
    assert n == 9 and z == 6
    assert ranking([-0.1, -0.2], [False, True]) == (1, 1, 0)
    assert ranking([1, 1], [True, True]) == (2, 0, 0)


def test_reversal_requires_persistence_strength_and_market():
    f = dict.fromkeys("UQTDZB", -2)

    def call(d, market):
        p = decide(f, [[0, v, market] for v in d])["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call([0.5] * 3, 0.1) == [1, 1, 1, -2]
    assert call([0.5] * 3, 0) == [-2, 1, 1, -2]
    assert call([0.1] * 3, 0.1) == [-2, -2, 1, -2]
    assert call([0, 2, 2], 0.1) == [-2] * 4
    f["D"] = 1
    assert call([0.5] * 3, 0.1) == [-2] * 4


def test_one_step_is_reconstructed_from_previous_issue():
    dates = [add_months(FIRST, j) for j in range(60)]
    ref = {
        j: (add_months(j, 1).replace(day=16), dict.fromkeys(BASKET, 100.1))
        for j in dates
    }
    cal = {j: (ref[j][0], {"sample": 100.1}) for j in dates}
    fits = {str(j)[:7] + "/1": fit(ref, j, 1, ref[j][0]) for j in dates[-4:-1]}
    at = ref[dates[-1]][0]

    def call():
        return evidence(cal, ref, dates[-1], at, fits, ["sample"])["sample"]

    base = call()
    assert len(base) == 3
    cal[dates[-1]][1]["sample"] = 99.9
    changed = call()
    assert changed[:2] == base[:2]
    assert changed[-1][0] - changed[-1][1] == pytest.approx(base[-1][0] - base[-1][1])
    cal[dates[-1]] = (add_months(at.replace(day=1), 1), {"sample": 99.9})
    with pytest.raises(ValueError, match="unavailable"):
        call()
