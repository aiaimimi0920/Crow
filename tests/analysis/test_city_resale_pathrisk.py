from collections import Counter
from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_pathrisk import learn, ready, stable, state
from scripts.analysis.run_city_resale_pathrisk import ceiling, metrics


def test_held_back_even_when_last_observation_is_public():
    w = {"origin": "2019-01-12"}
    end = date(2019, 7, 1)
    pub = date(2019, 8, 15)
    cal = {end: (pub, {})}
    assert not ready(w, end, date(2019, 9, 12), cal)
    assert not ready(w, date(2019, 8, 1), pub, cal)
    assert ready(w, date(2019, 8, 1), date(2019, 9, 12), cal)
    with pytest.raises(ValueError):
        learn({}, 0, w, {}, set(), cal, end, date(2019, 9, 12))


def test_features_use_only_signed_calls_and_never_fill_zero():
    assert state(0, -1, {"A": 1, "N": -1}) is None
    assert state(-1, 1, {"A": 1, "N": -1}) == (1, True, True, False, True)


def test_rolling_year_includes_straddling_calendar_years():
    rows = [(i, Fraction(1), Fraction(1)) for i in range(8, 26)]
    assert stable(rows)
    assert not stable(rows[:-1])
    assert not stable([(i, Fraction(int(i < 20)), Fraction()) for i in range(8, 26)])
    assert stable([(i, Fraction(1), Fraction(1)) for i in range(0, 84, 12)])


def test_rank_only_within_blocks_and_threshold_ties():
    p = {"rate": Fraction(1, 3)}
    out = metrics({1: [(p, 1), (p, -1)], 2: [({"rate": Fraction(1)}, -1)]}, "rate")
    assert out["auc"] == 0.5 and out["pairs"] == 1 and out["tp"] == 1
    assert ceiling([Counter({0.7: 1}), Counter({0.7: -1})])["best_min_net"] == 0
