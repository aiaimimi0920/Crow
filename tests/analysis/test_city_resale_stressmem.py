from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_stressmem import (
    contrary,
    decide,
    first_action,
    ranks,
    replay,
)
from src.analysis.six_month.contracts import add_months


def test_strict_quarter_and_rounding():
    assert not contrary([1001, 1000, 1000], -1)
    assert contrary([1001, 1001, 1000], -1)
    assert contrary([999, 999, 1000], 1)
    assert not contrary([999, 1000, 1000], 1)


def test_same_mask_for_every_city_and_placebo():
    a = np.zeros((60, 52), dtype=int)
    a[:6, 1:35] = -1
    a[:6, 0] = 1
    a[6, :34] = -1
    assert ranks(a, 0, -1) == [6, 0, 6, 51, 51, None, 0]
    assert ranks(-a, 0, 1) == [6, 0, 6, 51, 51, None, 0]
    assert ranks(a, 1, -1) is None
    a[0, 34] = 0
    assert ranks(a, 0, -1) is None


def test_ties_and_half_magnitude_control():
    c = {"forecast_pct": {"U": -1, "K": -2}}
    f = decide(c, [6, 2, 2, 38, 39, None, 41])["forecast_pct"]
    assert f["S"] == f["D"] == f["P"] == -2 and f["A"] == f["L"] == f["C"] == 1
    f = decide(c, [6, 2, 2, 39, 39, None, 41])["forecast_pct"]
    assert f["S"] == 1 and f["D"] == -1


def test_only_first_real_action_per_city_release():
    ledger = [["2022-01-19", "2021-12", "x", "SA", [], -1, 1]]
    late = [["2022-02-12", "2021-12", "x", "SA", [], -1, -1]]
    assert first_action([late, ledger]) == {"n": 1, "net": 1}
    ledger[0][3] = "A"
    assert first_action([late, ledger]) == {"n": 1, "net": -1}


def test_consensus_excludes_target_and_blocks_unpublished_month():
    m = date(2020, 1, 1)
    cal = {
        add_months(m, j): {
            "public_by_day": "2020-02-10",
            "ticks": {i: [1001 if i == 0 else 999] for i in range(52)},
        }
        for j in range(-62, 1)
    }

    def window(n):
        def cell(i):
            return {
                "forecast_pct": {"K": -2, "U": -2},
                "forecast_sign": {"K": -1 if i < n else 1},
                "observed_pct": 1,
                "observed_sign": 1,
            }

        return {
            "cities": {i: cell(i) for i in range(52)},
            "origin": "2020-02-12",
            "issued_on": "2020-02-14",
            "reference_month": "2020-01",
            "target_month": "2020-08",
            "label_ready": "2020-09-15",
        }

    assert replay([window(52)], [window(34)], cal)[0]["cities"][0]["history"] is None
    assert replay([window(52)], [window(35)], cal)[0]["cities"][0]["history"][:3] == [
        60,
        0,
        60,
    ]
    cal[min(cal)]["public_by_day"] = "2020-02-15"
    with pytest.raises(ValueError, match="unpublished"):
        replay([window(52)], [window(35)], cal)
