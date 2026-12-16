from datetime import date
from statistics import median

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_spread import (
    SCALE,
    Slope,
    Training,
    centered,
    decide,
    returns,
)
from src.analysis.six_month.contracts import add_months


def test_lad_with_tie_zero_and_outlier():
    model = Slope()
    model.add(0, 100)
    assert model.estimate() is None
    model.add(4, 1)
    model.add(-4, -3)
    assert model.estimate() == 0.25
    model.add(1, 1000)
    assert model.estimate() == 0.75
    model.add(20, -3)
    assert model.estimate() == 0
    model.add(-40, -80)
    assert model.estimate() == 1


@pytest.mark.parametrize("ties", [True, False])
def test_centering_excludes_self(ties):
    values = {k: i // 3 if ties else i for i, k in enumerate(BASKET)}
    expected = {
        k: v - median(x for j, x in values.items() if j != k) for k, v in values.items()
    }
    assert centered(values) == expected


def calendar():
    out = {}
    for i in range(60):
        m = add_months(date(2013, 1, 1), i)
        out[m] = (
            add_months(m, 1).replace(day=16),
            {k: 100 + j / 10 for j, k in enumerate(BASKET)},
        )
    return out


def test_exact_products_and_release():
    ref = calendar()
    m = date(2013, 6, 1)
    for h in (3, 6):
        x = returns(ref, m, date(2013, 7, 16), h, BASKET)
        assert x[BASKET[1]] == 1001**h * 1000 ** (6 - h) - 100 * SCALE
        with pytest.raises(ValueError, match="unpublished"):
            returns(ref, m, date(2013, 7, 15), h, BASKET)


@pytest.mark.parametrize(("stage", "gap"), [("initial", 2), ("revision", 1)])
def test_fit_waits_for_strictly_prior_maturity(stage, gap):
    ref = calendar()
    train = Training(ref, stage)
    m = add_months(date(2013, 6, 1), 35 + gap + 6)
    at = add_months(m, gap).replace(day=12 if gap == 2 else 16)
    assert train.advance(m, at) is None
    assert len(train.audit) == 35
    fit = train.advance(add_months(m, 1), add_months(at, 1))
    assert train.audit[-1]["target_month"] == str(m)[:7]
    assert len(train.audit) == 36
    assert fit and fit["slopes"] == {"3": 1, "6": 1}
    with pytest.raises(ValueError, match="clock"):
        train.advance(m, at)


def test_no_future_or_historical_revision():
    ref = calendar()
    m = date(2013, 6, 1)
    ref[m] = date(2013, 9, 1), ref[m][1]
    with pytest.raises(ValueError, match="unpublished"):
        Training(ref, "initial").advance(date(2017, 1, 1), date(2017, 3, 12))


def test_dual_disagreement_needs_market_alignment_and_nonzero_q():
    fit = {"slopes": {"3": 0.5, "6": 0.25}, "centers_pct": {"3": 1.0, "6": 2.0}}
    old = dict.fromkeys("UFAQ", 2)
    assert decide(old, fit, {"3": -2, "6": -3})["forecast_pct"]["B"] == -1
    pct = decide(old, fit, {"3": -2, "6": -2})["forecast_pct"]
    assert pct["B"] == pct["M"] == 2 and pct["S"] == pct["T"] == -1
    pct = decide({**old, "Q": -2}, fit, {"3": 1, "6": 2})["forecast_pct"]
    assert pct["B"] == -2 and pct["N"] == 1
    assert decide({**old, "Q": 0}, fit, {"3": 1, "6": 2})["forecast_pct"]["N"] == 0
    assert set(decide(old, None, {})["forecast_pct"].values()) == {2}
