from datetime import date

import pytest

from scripts.analysis.city_resistance_source import (
    BASKET,
    GROUPS,
    HOLDOUT_CITIES,
    WIDE,
    single_copy,
)
from scripts.analysis.city_resistance_transfer import nonoverlap, propose, replay
from scripts.analysis.run_city_resistance_transfer import compare


def test_disjoint_and_no_other_page_exception():
    assert len(set(WIDE)) == 20 and all(len(g) == 4 for g in GROUPS.values())
    assert not set(WIDE).intersection((*BASKET, *HOLDOUT_CITIES))
    with pytest.raises(ValueError, match="unexpected source"):
        single_copy({"observation_month": "2017-02", "size_pages": ["unknown"]}, {})


def test_timing_and_credit_agreement():
    c = {"forecast_pct": {"union": 2.0}, "warning": False}
    market = {"up": 11, "down": 5, "flat": 0}
    votes = dict.fromkeys("SWC", -1)

    def call(m, signals):
        return propose(c, market, signals, m, 1, {"up": 0.8, "down": 0.1})

    assert call(date(2013, 5, 1), votes)["Q"] == 2
    assert call(date(2013, 6, 1), {**votes, "C": 0})["Q"] == 2
    p = call(date(2013, 6, 1), votes)
    assert p["Q"] == -1 and p["B"] == 0.5
    assert propose(c, market, votes, date(2013, 6, 1), 0, None)["B"] == -1


def test_nonoverlap_keeps_first_not_best_and_is_city_specific():
    def cell(changed, actual):
        return {
            "forecast_pct": {"B": -1 if changed else 2, "Q": 2},
            "forecast_sign": {"B": -1 if changed else 1, "Q": 1},
            "observed_sign": actual,
            "observed_pct": actual,
        }

    ws = [
        {"cities": {"甲": cell(True, 1 if i == 0 else -1), "乙": cell(i == 1, -1)}}
        for i in range(7)
    ]
    got = nonoverlap(ws)
    assert (got["n"], got["gained"], got["lost"]) == (3, 2, 1)


def test_date_mismatch_is_not_a_paired_replay():
    with pytest.raises(ValueError, match="unmatched"):
        compare({"windows": [{"origin": "a"}]}, {"windows": [{"origin": "b"}]})
    with pytest.raises(ValueError):
        replay(({}, {}), GROUPS, "initial", [], [{}], audit=True)
